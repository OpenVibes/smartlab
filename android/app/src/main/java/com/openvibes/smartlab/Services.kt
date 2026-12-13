package com.openvibes.smartlab

import android.app.DownloadManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.IBinder
import android.util.Base64
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Call

/**
 * Optional Live mode: a `specialUse` foreground service holding `GET /api/v1/stream` open
 * with exponential backoff on disconnects, firing run notifications immediately from `run` events
 * and broadcasting all events onto [Bus].
 */
class LiveService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var loop: Job? = null
    @Volatile private var activeCall: Call? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            Store(this).live = false
            running.value = false
            status.value = "Off"
            stopSelf()
            return START_NOT_STICKY
        }
        Notify.channels(this)
        ServiceCompat.startForeground(
            this,
            ID,
            ongoing("Connecting…"),
            if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0,
        )
        running.value = true
        if (loop?.isActive != true) loop = scope.launch { runLoop() }
        return START_STICKY
    }

    private suspend fun runLoop() {
        var failures = 0
        var lastPoll = 0L
        while (scope.isActive) {
            val store = Store(this)
            val api = store.api()
            if (!store.live || api == null) {
                running.value = false
                status.value = "Off"
                stopSelf()
                return
            }

            // Catch up on any runs that changed while disconnected.
            val polled = RunWatcher.poll(this)
            lastPoll = System.currentTimeMillis()
            if (polled >= 0) Bus.ping()

            val host = api.base.substringAfter("://").trimEnd('/')
            var signedOut = false
            try {
                val call = api.stream()
                activeCall = call
                call.execute().use { resp ->
                    if (resp.code == 401) {
                        signedOut = true
                    } else if (resp.isSuccessful) {
                        failures = 0
                        updateStatus("Connected · $host")
                        val source = resp.body?.source()
                        val parser = SseParser()
                        while (scope.isActive && source != null) {
                            val line = source.readUtf8Line() ?: break
                            val frame = parser.line(line) ?: continue
                            val ev = Parse.streamEvent(frame.second) ?: continue
                            if (ev is StreamEvent.RunUpdated) {
                                RunWatcher.onRunEvent(this, ev.run)
                            }
                            Bus.emit(ev)
                        }
                    }
                }
            } catch (_: Exception) {
                // Network drop or cancelled call; fall through to reconnect with backoff.
            } finally {
                activeCall = null
            }

            if (!scope.isActive) return
            if (signedOut) {
                updateStatus("Signed out")
                Store(this).live = false
                running.value = false
                stopSelf()
                return
            }

            failures++
            val waitSec = backoff(failures)
            updateStatus("Reconnecting in ${waitSec}s")
            val deadline = System.currentTimeMillis() + waitSec * 1000L
            while (scope.isActive && System.currentTimeMillis() < deadline) {
                val now = System.currentTimeMillis()
                if (now - lastPoll >= FALLBACK_POLL_MS) {
                    RunWatcher.poll(this)
                    lastPoll = System.currentTimeMillis()
                }
                val step = minOf(2000L, (deadline - System.currentTimeMillis()).coerceAtLeast(0L))
                if (step > 0) delay(step)
            }
        }
    }

    private fun updateStatus(text: String) {
        status.value = text
        try {
            NotificationManagerCompat.from(this).notify(ID, ongoing(text))
        } catch (_: SecurityException) {
        }
    }

    private fun ongoing(text: String) = NotificationCompat.Builder(this, CH_LIVE)
        .setSmallIcon(R.drawable.ic_stat_smartlab)
        .setColor(ACCENT_INT)
        .setContentTitle("Smart Lab · Live")
        .setContentText(text)
        .setOngoing(true)
        .setOnlyAlertOnce(true)
        .setSilent(true)
        .setContentIntent(
            PendingIntent.getActivity(
                this,
                ID,
                Intent(this, MainActivity::class.java).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        )
        .addAction(
            R.drawable.ic_stat_smartlab,
            "Stop",
            PendingIntent.getService(
                this,
                ID + 1,
                Intent(this, LiveService::class.java).setAction(ACTION_STOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        )
        .build()

    override fun onDestroy() {
        activeCall?.cancel()
        scope.cancel()
        running.value = false
        if (!Store(this).live) status.value = "Off"
        super.onDestroy()
    }

    companion object {
        const val ID = 4301
        const val ACTION_STOP = "com.openvibes.smartlab.STOP_LIVE"
        private const val FALLBACK_POLL_MS = 30_000L
        val status = MutableStateFlow("Off")
        val running = MutableStateFlow(false)

        fun apply(context: Context) {
            val s = Store(context)
            val i = Intent(context, LiveService::class.java)
            if (s.live && s.signedIn) {
                try {
                    context.startForegroundService(i)
                } catch (_: Exception) {
                    // Android 12+ may restrict starting FGS from background; starts next time app opens.
                }
            } else {
                running.value = false
                status.value = "Off"
                context.stopService(i)
            }
        }
    }
}

/** Handles notification actions (e.g. "Re-run" on the same runtime). */
class ActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val runId = intent.getLongExtra(EXTRA_RUN, 0L)
        val action = intent.getStringExtra(EXTRA_ACTION).orEmpty()
        if (runId <= 0L || action.isEmpty()) return
        val pending = goAsync()

        CoroutineScope(Dispatchers.IO).launch {
            try {
                val api = Store(context).api()
                if (api == null) {
                    Notify.statusToast(context, runId, "Not signed in", "Open Smart Lab to sign in.", ok = false)
                    return@launch
                }
                if (action == "rerun") {
                    val created = api.rerun(runId)
                    Bus.emit(StreamEvent.RunUpdated(created))
                    Notify.statusToast(
                        context,
                        runId,
                        "Re-run started",
                        "#${created.number} ${created.displayTitle} on ${created.runtime?.name ?: "runtime"}",
                        openTargetRunId = created.id,
                        ok = true,
                    )
                }
            } catch (e: Exception) {
                Notify.statusToast(context, runId, "Couldn't re-run", e.message ?: "Server unreachable", ok = false)
            } finally {
                pending.finish()
            }
        }
    }
}

/** Downloads files and model zips with Android DownloadManager + Bearer header, and decodes bitmaps safely. */
object MediaHelper {
    fun enqueueDownload(context: Context, url: String, authHeader: String?, filename: String, title: String = filename): Boolean {
        return try {
            val cleanName = filename.replace(Regex("[^A-Za-z0-9._-]"), "_").ifBlank { "download" }
            val req = DownloadManager.Request(Uri.parse(url))
                .setTitle(title)
                .setDescription("Smart Lab download")
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, cleanName)
                .setAllowedOverMetered(true)
                .setAllowedOverRoaming(true)
            if (!authHeader.isNullOrBlank()) {
                req.addRequestHeader("Authorization", authHeader)
            }
            val dm = context.getSystemService(DownloadManager::class.java)
            dm.enqueue(req)
            true
        } catch (_: Exception) {
            false
        }
    }

    suspend fun decodeBase64Bitmap(b64: String, maxDim: Int = 1440): Bitmap? = withContext(Dispatchers.Default) {
        try {
            val bytes = Base64.decode(b64.trim(), Base64.DEFAULT)
            decodeBytes(bytes, maxDim)
        } catch (_: Exception) {
            null
        }
    }

    fun decodeBytes(bytes: ByteArray, maxDim: Int = 1600): Bitmap? {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            var sample = 1
            while (bounds.outWidth / (sample * 2) >= maxDim || bounds.outHeight / (sample * 2) >= maxDim) {
                sample *= 2
            }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
        } catch (_: Exception) {
            null
        }
    }
}
