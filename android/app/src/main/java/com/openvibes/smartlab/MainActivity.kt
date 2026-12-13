package com.openvibes.smartlab

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.ui.C
import com.openvibes.smartlab.ui.CardRadius
import com.openvibes.smartlab.ui.ModelDetailScreen
import com.openvibes.smartlab.ui.ModelsScreen
import com.openvibes.smartlab.ui.NotebookDetailScreen
import com.openvibes.smartlab.ui.NotebooksScreen
import com.openvibes.smartlab.ui.RunDetailScreen
import com.openvibes.smartlab.ui.RunsScreen
import com.openvibes.smartlab.ui.RuntimesScreen
import com.openvibes.smartlab.ui.SettingsScreen
import com.openvibes.smartlab.ui.SignInScreen
import com.openvibes.smartlab.ui.SmartLabTheme

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()
    private var afterPermission: (() -> Unit)? = null

    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        val cb = afterPermission
        afterPermission = null
        cb?.invoke()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        Notify.channels(this)
        PollWorker.schedule(this)
        LiveService.apply(this)
        if (savedInstanceState == null) handle(intent)

        setContent {
            SmartLabTheme {
                BackHandler(enabled = model.stack.size > 1) { model.back() }
                CompositionLocalProvider(LocalContentColor provides C.text) {
                    Box(Modifier.fillMaxSize().background(C.bg)) {
                        AnimatedContent(
                            targetState = model.screen,
                            transitionSpec = { fadeIn() togetherWith fadeOut() },
                            label = "screen",
                        ) { screen ->
                            when (screen) {
                                is Screen.SignIn -> SignInScreen(
                                    model = model,
                                    askNotificationsStep = screen.askNotifications,
                                    requestNotifications = { onDone ->
                                        if (Build.VERSION.SDK_INT >= 33) {
                                            afterPermission = onDone
                                            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                                        } else {
                                            onDone()
                                        }
                                    },
                                )
                                is Screen.Runs -> RunsScreen(model)
                                is Screen.RunDetail -> RunDetailScreen(model, screen.id)
                                is Screen.Notebooks -> NotebooksScreen(model)
                                is Screen.NotebookDetail -> NotebookDetailScreen(model, screen.id, screen.openRunJob)
                                is Screen.Runtimes -> RuntimesScreen(model)
                                is Screen.Models -> ModelsScreen(model)
                                is Screen.ModelDetail -> ModelDetailScreen(model, screen.ref)
                                is Screen.Settings -> SettingsScreen(model)
                            }
                        }

                        model.toast?.let { toast ->
                            Row(
                                Modifier
                                    .align(Alignment.BottomCenter)
                                    .navigationBarsPadding()
                                    .imePadding()
                                    .padding(bottom = 78.dp, start = 16.dp, end = 16.dp)
                                    .clip(CardRadius)
                                    .background(C.raised)
                                    .border(1.dp, C.line2, CardRadius)
                                    .padding(start = 14.dp, end = if (toast.action.isEmpty()) 14.dp else 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    toast.text,
                                    color = C.text,
                                    fontSize = 13.5.sp,
                                    modifier = Modifier.weight(1f, fill = false).padding(vertical = 11.dp),
                                )
                                if (toast.action.isNotEmpty()) {
                                    TextButton(onClick = { model.toast = null; toast.run() }) {
                                        Text(toast.action, color = C.accent, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        val s = model.screen
        Store.openRunId = if (s is Screen.RunDetail) s.id else 0L
    }

    override fun onPause() {
        Store.openRunId = 0L
        super.onPause()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(intent: Intent?) {
        intent ?: return
        if (BuildConfig.DEBUG && hasTestHooks(intent)) {
            val notifyRaw = intent.getStringExtra("test_notify")
            val notifyId = notifyRaw?.toLongOrNull() ?: intent.getLongExtra("test_notify", 0L)
            model.runTestHook(
                server = intent.getStringExtra("test_server"),
                email = intent.getStringExtra("test_email"),
                password = intent.getStringExtra("test_password"),
                open = intent.getStringExtra("test_open"),
                notifyRunId = notifyId,
            )
            return
        }
        val runId = intent.getLongExtra(EXTRA_RUN, 0L)
        if (runId > 0L && model.store.signedIn) {
            model.goRoot(Screen.Runs)
            model.openRun(runId)
        }
    }

    private fun hasTestHooks(intent: Intent): Boolean =
        intent.hasExtra("test_server") ||
            intent.hasExtra("test_email") ||
            intent.hasExtra("test_password") ||
            intent.hasExtra("test_open") ||
            intent.hasExtra("test_notify")
}
