package com.openvibes.smartlab

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.flow.MutableSharedFlow
import java.util.concurrent.TimeUnit

const val ACCENT_INT = 0xFFFF6A2B.toInt()
const val EXTRA_RUN = "run_id"
const val EXTRA_ACTION = "action"
const val TAG_RUN = "run"

/** Broadcasts live SSE events and refresh pings across LiveService, PollWorker, ActionReceiver, and the UI. */
object Bus {
    val events = MutableSharedFlow<StreamEvent>(extraBufferCapacity = 64)
    val refresh = MutableSharedFlow<Unit>(extraBufferCapacity = 8)

    fun emit(e: StreamEvent) {
        events.tryEmit(e)
    }

    fun ping() {
        refresh.tryEmit(Unit)
    }
}

fun notificationId(runId: Long): Int = ((runId % (Int.MAX_VALUE / 4)).toInt()).coerceAtLeast(1)

object Notify {
    fun channels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        val sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
        val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build()
        listOf(
            NotificationChannel(CH_FINISHED, "Run finished", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Batch runs that finished or were cancelled"
                setSound(sound, attrs)
            },
            NotificationChannel(CH_FAILED, "Run failed", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Batch runs that failed with an error"
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 250, 150, 250)
                setSound(sound, attrs)
            },
            NotificationChannel(CH_LIVE, "Live connection", NotificationManager.IMPORTANCE_MIN).apply {
                description = "Ongoing notification while Live mode holds the server event stream open"
                setShowBadge(false)
                setSound(null, null)
            },
        ).forEach(nm::createNotificationChannel)
    }

    fun allowed(context: Context): Boolean =
        NotificationManagerCompat.from(context).areNotificationsEnabled() &&
            (Build.VERSION.SDK_INT < 33 ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

    fun openRunIntent(context: Context, runId: Long, reqCodeOffset: Int = 0): PendingIntent {
        val i = Intent(context, MainActivity::class.java)
            .setFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(EXTRA_RUN, runId)
        return PendingIntent.getActivity(
            context,
            notificationId(runId) * 4 + reqCodeOffset,
            i,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun rerunIntent(context: Context, runId: Long): PendingIntent {
        val i = Intent(context, ActionReceiver::class.java)
            .setAction("com.openvibes.smartlab.rerun.$runId")
            .putExtra(EXTRA_RUN, runId)
            .putExtra(EXTRA_ACTION, "rerun")
        return PendingIntent.getBroadcast(
            context,
            notificationId(runId) * 4 + 2,
            i,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    fun postRun(context: Context, plan: RunNotifyPlan) {
        if (!allowed(context)) return
        val id = notificationId(plan.runId)
        val b = NotificationCompat.Builder(context, plan.channel)
            .setSmallIcon(R.drawable.ic_stat_smartlab)
            .setColor(ACCENT_INT)
            .setContentTitle(plan.title)
            .setContentText(plan.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(plan.text))
            .setShowWhen(true)
            .setAutoCancel(true)
            .setContentIntent(openRunIntent(context, plan.runId, 0))
            .setPriority(if (plan.channel == CH_FAILED) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)

        if (plan.canRerun) {
            b.addAction(
                NotificationCompat.Action.Builder(
                    R.drawable.ic_stat_smartlab,
                    "Re-run",
                    rerunIntent(context, plan.runId),
                ).setShowsUserInterface(false).build()
            )
        }
        b.addAction(
            NotificationCompat.Action.Builder(
                R.drawable.ic_stat_smartlab,
                "Open",
                openRunIntent(context, plan.runId, 1),
            ).build()
        )
        try {
            NotificationManagerCompat.from(context).notify(TAG_RUN, id, b.build())
        } catch (_: SecurityException) {
        }
    }

    fun statusToast(context: Context, runId: Long, title: String, text: String, openTargetRunId: Long = runId, ok: Boolean = true) {
        if (!allowed(context)) return
        val b = NotificationCompat.Builder(context, CH_FINISHED)
            .setSmallIcon(R.drawable.ic_stat_smartlab)
            .setColor(ACCENT_INT)
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(openRunIntent(context, openTargetRunId, 3))
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
        if (ok) b.setTimeoutAfter(4000)
        try {
            NotificationManagerCompat.from(context).notify(TAG_RUN, notificationId(runId), b.build())
        } catch (_: SecurityException) {
        }
    }

    fun cancel(context: Context, runId: Long) {
        context.getSystemService(NotificationManager::class.java).cancel(TAG_RUN, notificationId(runId))
    }
}

/** Polls recent runs and dispatches status-change notifications. Shared by PollWorker and LiveService. */
object RunWatcher {
    /** Polls `GET /api/v1/runs?limit=30`, compares against saved statuses, and posts notifications. Returns posted count or -1 on error. */
    suspend fun poll(context: Context): Int {
        val store = Store(context)
        val api = store.api() ?: return 0
        val runs = try {
            api.runs(limit = 30)
        } catch (_: ApiException) {
            return -1
        }
        val prefs = store.notifyPrefs()
        val plans = store.tracker { it.observeBatch(runs, prefs) }
        var posted = 0
        for (p in plans) {
            if (p.runId == Store.openRunId) continue
            Notify.postRun(context, p)
            posted++
        }
        if (plans.isNotEmpty()) Bus.ping()
        return posted
    }

    /** Handles a single live `run` event from SSE. */
    fun onRunEvent(context: Context, run: LabRun) {
        val store = Store(context)
        val prefs = store.notifyPrefs()
        val plan = store.tracker { it.observeOne(run, prefs) } ?: return
        if (plan.runId == Store.openRunId) return
        Notify.postRun(context, plan)
    }
}

class PollWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        RunWatcher.poll(applicationContext)
        return Result.success()
    }

    companion object {
        private const val NAME = "smartlab-runs-poll"

        fun schedule(context: Context) {
            val wm = WorkManager.getInstance(context)
            if (!Store(context).signedIn) {
                wm.cancelUniqueWork(NAME)
                return
            }
            val request = PeriodicWorkRequestBuilder<PollWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            wm.enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.UPDATE, request)
        }

        fun cancel(context: Context) = WorkManager.getInstance(context).cancelUniqueWork(NAME)
    }
}
