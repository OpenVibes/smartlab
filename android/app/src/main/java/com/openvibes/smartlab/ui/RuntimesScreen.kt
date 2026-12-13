package com.openvibes.smartlab.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.Runtime
import com.openvibes.smartlab.Screen
import com.openvibes.smartlab.relativeTime
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RuntimesScreen(model: AppModel) {
    LaunchedEffect(Unit) {
        if (model.runtimes.isEmpty()) model.refreshRuntimes(silent = false)
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            RootTopBar(
                title = "Runtimes",
                badge = model.runtimes.count { it.online }.let { if (it > 0) "$it online" else "" },
                onSettings = { model.open(Screen.Settings) },
            )
        },
        bottomBar = {
            BottomNav(
                active = Screen.Runtimes,
                activeRunsCount = model.activeRunsCount,
                onSelect = { model.switchTab(it) },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            model.runtimesError?.let { ErrorBanner(it, onRetry = { model.refreshRuntimes() }) }

            PullToRefreshBox(
                isRefreshing = model.loadingRuntimes,
                onRefresh = { model.refreshRuntimes(silent = false) },
                modifier = Modifier.fillMaxSize(),
            ) {
                LazyColumn(
                    Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (model.runtimes.isEmpty() && !model.loadingRuntimes) {
                        item { EmptyState("No runtimes yet", "Add machines, SSH GPU boxes, Colab, or Kaggle in the web app.") }
                    } else {
                        items(model.runtimes, key = { it.id }) { rt ->
                            RuntimeCard(rt)
                        }
                    }

                    item(key = "web_hint") {
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .clip(CardRadius)
                                .background(C.surface)
                                .border(1.dp, C.line, CardRadius)
                                .padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(Icons.Outlined.Info, contentDescription = null, tint = C.muted, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(10.dp))
                            Text(
                                "Add, connect, or configure runtimes from the Smart Lab web app.",
                                color = C.muted,
                                fontSize = 12.5.sp,
                            )
                        }
                    }
                    item { Spacer(Modifier.height(10.dp)) }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RuntimeCard(rt: Runtime) {
    val stateColor = C.runtimeStateColor(rt.state)

    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, if (rt.online) C.line2 else C.line, CardRadius)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // Header: kind icon, name, kind pill, state chip
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(
                runtimeKindIcon(rt.kind),
                contentDescription = runtimeKindLabel(rt.kind),
                tint = if (rt.online) C.text else C.muted,
                modifier = Modifier.size(19.dp),
            )
            Spacer(Modifier.width(8.dp))
            Text(
                rt.name,
                color = C.text,
                fontSize = 15.5.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            Pill(runtimeKindLabel(rt.kind), color = C.muted, bg = C.raised, border = C.line, mono = true)
            Spacer(Modifier.width(6.dp))
            Pill(
                text = rt.state,
                color = stateColor,
                bg = C.runtimeStateSoft(rt.state),
                border = stateColor.copy(alpha = 0.4f),
                mono = true,
            )
        }

        // GPUs + VRAM
        if (rt.info.gpus.isNotEmpty()) {
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                for (gpu in rt.info.gpus) {
                    val vram = if (gpu.memMb > 0) String.format(Locale.ENGLISH, " · %.1f GB VRAM", gpu.memMb / 1024.0) else ""
                    Text(
                        "${gpu.name}$vram",
                        color = C.text,
                        fontFamily = Mono,
                        fontSize = 12.sp,
                    )
                }
            }
        } else if (rt.kind == "kaggle") {
            Text(
                "Default accelerator: ${rt.configAccelerator}",
                color = C.muted,
                fontFamily = Mono,
                fontSize = 12.sp,
            )
        }

        // Live stats bars (GPU util, GPU memory, RAM)
        if (rt.stats.hasAny) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                rt.stats.gpuUtil?.let { util ->
                    val tempStr = rt.stats.gpuTemp?.let { " · ${it.toInt()}°C" } ?: ""
                    StatBarRow(
                        label = "GPU util",
                        value = "${util.toInt()}%$tempStr",
                        fraction = (util / 100.0).toFloat(),
                        color = C.accent,
                    )
                }
                val gmUsed = rt.stats.gpuMemUsed
                val gmTotal = rt.stats.gpuMemTotal
                if (gmUsed != null && gmTotal != null && gmTotal > 0) {
                    StatBarRow(
                        label = "GPU mem",
                        value = String.format(Locale.ENGLISH, "%.1f / %.1f GB", gmUsed / 1024.0, gmTotal / 1024.0),
                        fraction = (gmUsed / gmTotal).toFloat(),
                        color = C.amber,
                    )
                }
                val ramUsed = rt.stats.ramUsed
                val ramTotal = rt.stats.ramTotal
                if (ramUsed != null && ramTotal != null && ramTotal > 0) {
                    StatBarRow(
                        label = "RAM",
                        value = String.format(Locale.ENGLISH, "%.1f / %.1f GB", ramUsed, ramTotal),
                        fraction = (ramUsed / ramTotal).toFloat(),
                        color = C.mint,
                    )
                }
            }
        }

        // Packages (torch, CUDA, python, etc.)
        val pkgChips = buildList {
            if (rt.info.cuda.isNotBlank()) add("CUDA ${rt.info.cuda}")
            rt.info.packages["torch"]?.let { add("torch $it") }
            if (rt.info.python.isNotBlank()) add("py ${rt.info.python}")
            rt.info.packages.entries.filter { it.key != "torch" }.take(3).forEach { (k, v) -> add("$k $v") }
        }
        if (pkgChips.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (chip in pkgChips) {
                    Pill(chip, color = C.muted, bg = C.bg, border = C.line, mono = true)
                }
            }
        }

        // Error if any
        if (rt.error.isNotBlank()) {
            Text(rt.error, color = C.failed, fontFamily = Mono, fontSize = 11.5.sp)
        }

        // Footer: active runs, last seen
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            val activeLabel = when {
                rt.activeRuns == 1 -> "1 active run"
                rt.activeRuns > 1 -> "${rt.activeRuns} active runs"
                else -> "0 active runs"
            }
            Text(
                activeLabel,
                color = if (rt.activeRuns > 0) C.accent else C.muted,
                fontFamily = Mono,
                fontSize = 11.5.sp,
            )
            Text(
                rt.lastSeen?.let { "seen ${relativeTime(it)}" } ?: if (rt.online) "ready" else "never seen",
                color = C.faint,
                fontFamily = Mono,
                fontSize = 11.5.sp,
            )
        }
    }
}

@Composable
private fun StatBarRow(label: String, value: String, fraction: Float, color: androidx.compose.ui.graphics.Color) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(label, color = C.muted, fontFamily = Mono, fontSize = 11.sp)
            Text(value, color = C.text, fontFamily = Mono, fontSize = 11.5.sp)
        }
        FlatProgressBar(fraction = fraction, color = color, trackColor = C.bg, height = 5.dp)
    }
}
