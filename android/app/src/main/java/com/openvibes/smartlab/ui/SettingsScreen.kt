package com.openvibes.smartlab.ui

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.BuildConfig
import com.openvibes.smartlab.LiveService
import com.openvibes.smartlab.Notify

@Composable
fun SettingsScreen(model: AppModel) {
    val context = LocalContext.current
    val liveStatus by LiveService.status.collectAsState()
    val notificationsEnabled = Notify.allowed(context)

    Scaffold(
        containerColor = C.bg,
        topBar = {
            DetailTopBar(
                title = "Settings",
                onBack = { model.back() },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .navigationBarsPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // Account & server
            SettingsCard("Account") {
                SettingsInfoRow("Name", model.store.name.ifBlank { "—" })
                HorizontalDivider(color = C.line)
                SettingsInfoRow("Email", model.store.email.ifBlank { "—" })
                HorizontalDivider(color = C.line)
                SettingsInfoRow("Role", model.store.role.ifBlank { "—" })
                HorizontalDivider(color = C.line)
                SettingsInfoRow("Server", model.store.server.trimEnd('/'), mono = true)
            }

            if (!notificationsEnabled) {
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clip(CardRadius)
                        .background(C.amberSoft)
                        .border(1.dp, C.amber.copy(alpha = 0.4f), CardRadius)
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "System notifications are turned off for Smart Lab.",
                        color = C.text,
                        fontSize = 13.sp,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(
                        onClick = {
                            val i = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                            try { context.startActivity(i) } catch (_: Exception) {}
                        }
                    ) {
                        Text("Enable", color = C.amber, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            // Notifications & Live mode
            SettingsCard("Notifications") {
                SettingsSwitchRow(
                    title = "Run finished",
                    detail = "Notify with metrics when a batch run finishes or is cancelled",
                    checked = model.notifyFinished,
                    onCheckedChange = { model.setNotifyFinishedPref(it) },
                )
                HorizontalDivider(color = C.line)
                SettingsSwitchRow(
                    title = "Run failed",
                    detail = "High-priority alert with the error's first line when a run fails",
                    checked = model.notifyFailed,
                    onCheckedChange = { model.setNotifyFailedPref(it) },
                )
                HorizontalDivider(color = C.line)
                SettingsSwitchRow(
                    title = "Live mode",
                    detail = if (model.liveMode) "Foreground stream · $liveStatus" else "Keep SSE open in the background for instant alerts (otherwise polls every 15 min)",
                    checked = model.liveMode,
                    onCheckedChange = { model.setLive(it) },
                )
            }

            // Sign out
            OutlinedButton(
                onClick = { model.signOut() },
                shape = CardRadius,
                border = androidx.compose.foundation.BorderStroke(1.dp, C.failed.copy(alpha = 0.55f)),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = C.failed),
                modifier = Modifier.fillMaxWidth().height(46.dp),
            ) {
                Text("Sign out", fontWeight = FontWeight.SemiBold, fontSize = 14.5.sp)
            }

            Text(
                "Smart Lab Android v${BuildConfig.VERSION_NAME}",
                color = C.faint,
                fontFamily = Mono,
                fontSize = 11.5.sp,
                modifier = Modifier.align(Alignment.CenterHorizontally).padding(top = 4.dp),
            )
        }
    }
}

@Composable
private fun SettingsCard(title: String, content: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Kicker(title, modifier = Modifier.padding(start = 2.dp))
        Column(
            Modifier
                .fillMaxWidth()
                .clip(CardRadius)
                .background(C.surface)
                .border(1.dp, C.line, CardRadius)
                .padding(horizontal = 14.dp, vertical = 4.dp),
        ) {
            content()
        }
    }
}

@Composable
private fun SettingsInfoRow(label: String, value: String, mono: Boolean = false) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 11.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, color = C.muted, fontSize = 13.5.sp)
        Text(
            value,
            color = C.text,
            fontSize = if (mono) 12.5.sp else 13.5.sp,
            fontFamily = if (mono) Mono else null,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
private fun SettingsSwitchRow(
    title: String,
    detail: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, color = C.text, fontSize = 14.sp, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(2.dp))
            Text(detail, color = C.muted, fontSize = 12.sp, lineHeight = 16.5.sp)
        }
        Switch(checked = checked, onCheckedChange = onCheckedChange, colors = switchColors())
    }
}
