package com.openvibes.smartlab.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ArrowDropDown
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.LabRun
import com.openvibes.smartlab.RunFilter
import com.openvibes.smartlab.Screen
import com.openvibes.smartlab.formatDuration
import com.openvibes.smartlab.formatMetric
import com.openvibes.smartlab.headlineMetrics
import com.openvibes.smartlab.shortTime

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RunsScreen(model: AppModel) {
    var projectMenuOpen by remember { mutableStateOf(false) }
    val selectedProjectName = remember(model.runProjectSlug, model.projects) {
        model.projects.firstOrNull { it.slug == model.runProjectSlug }?.name ?: "All projects"
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            RootTopBar(
                title = "Runs",
                badge = if (model.activeRunsCount > 0) "${model.activeRunsCount} live" else "",
                onSettings = { model.open(Screen.Settings) },
            )
        },
        bottomBar = {
            BottomNav(
                active = Screen.Runs,
                activeRunsCount = model.activeRunsCount,
                onSelect = { model.switchTab(it) },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            // Filter chips + Project filter
            Row(
                Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                for (f in RunFilter.entries) {
                    FilterChipFlat(
                        label = f.label,
                        selected = model.runFilter == f,
                        onClick = { model.setRunFilterAndReload(f) },
                    )
                }

                Box {
                    Row(
                        Modifier
                            .clip(ChipRadius)
                            .background(if (model.runProjectSlug != null) C.raised else C.surface)
                            .border(1.dp, if (model.runProjectSlug != null) C.line2 else C.line, ChipRadius)
                            .clickable { projectMenuOpen = true }
                            .padding(start = 10.dp, end = 6.dp, top = 6.dp, bottom = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            selectedProjectName,
                            color = if (model.runProjectSlug != null) C.text else C.muted,
                            fontSize = 12.5.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 1,
                        )
                        Icon(Icons.Outlined.ArrowDropDown, contentDescription = "Filter project", tint = C.muted, modifier = Modifier.size(16.dp))
                    }
                    DropdownMenu(
                        expanded = projectMenuOpen,
                        onDismissRequest = { projectMenuOpen = false },
                        containerColor = C.raised,
                    ) {
                        DropdownMenuItem(
                            text = { Text("All projects", color = if (model.runProjectSlug == null) C.accent else C.text, fontSize = 13.5.sp) },
                            onClick = { projectMenuOpen = false; model.setRunProjectAndReload(null) },
                        )
                        for (p in model.projects) {
                            DropdownMenuItem(
                                text = {
                                    Text(
                                        p.name,
                                        color = if (model.runProjectSlug == p.slug) C.accent else C.text,
                                        fontSize = 13.5.sp,
                                    )
                                },
                                onClick = { projectMenuOpen = false; model.setRunProjectAndReload(p.slug) },
                            )
                        }
                    }
                }
            }

            model.runsError?.let { err ->
                ErrorBanner(err, onRetry = { model.refreshRuns(silent = false) })
            }

            PullToRefreshBox(
                isRefreshing = model.loadingRuns,
                onRefresh = {
                    model.refreshRuns(silent = false)
                    model.refreshProjects()
                },
                modifier = Modifier.fillMaxSize(),
            ) {
                if (model.runs.isEmpty() && !model.loadingRuns) {
                    LazyColumn(Modifier.fillMaxSize()) {
                        item {
                            EmptyState(
                                title = when (model.runFilter) {
                                    RunFilter.ACTIVE -> "No active runs"
                                    RunFilter.FAILED -> "No failed runs"
                                    RunFilter.STARRED -> "No starred runs"
                                    RunFilter.ALL -> "No runs yet"
                                },
                                detail = "Start a notebook as a job from the Notebooks tab.",
                            )
                        }
                    }
                } else {
                    LazyColumn(
                        Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        items(model.runs, key = { it.id }) { run ->
                            RunRowCard(run = run, onClick = { model.openRun(run.id) })
                        }
                        item { Spacer(Modifier.height(12.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun RunRowCard(run: LabRun, onClick: () -> Unit) {
    val statusColor = C.runStatusColor(run.status)
    val headlines = remember(run.summary) { headlineMetrics(run.summary, 2) }
    val dur = remember(run.durationS) { formatDuration(run.durationS) }

    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, if (run.isRunning) C.accent.copy(alpha = 0.35f) else C.line, CardRadius)
            .clickable(onClick = onClick)
            .padding(12.dp)
    ) {
        // Line 1: status dot + #number title + star + time
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusDot(color = statusColor, pulsing = run.isRunning, size = 8.dp)
            Spacer(Modifier.width(8.dp))
            Text(
                "#${run.number}",
                fontFamily = Mono,
                fontSize = 12.5.sp,
                color = C.muted,
                fontWeight = FontWeight.Medium,
            )
            Spacer(Modifier.width(6.dp))
            Text(
                run.displayTitle,
                color = C.text,
                fontSize = 14.5.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (run.starred) {
                Spacer(Modifier.width(4.dp))
                Icon(Icons.Rounded.Star, contentDescription = "Starred", tint = C.amber, modifier = Modifier.size(15.dp))
            }
            val t = shortTime(run.startedAt ?: run.createdAt)
            if (t.isNotEmpty()) {
                Spacer(Modifier.width(8.dp))
                Text(t, fontFamily = Mono, fontSize = 11.sp, color = C.faint)
            }
        }

        Spacer(Modifier.height(6.dp))

        // Line 2: notebook · runtime (with kind icon) + duration
        Row(verticalAlignment = Alignment.CenterVertically) {
            val nbName = run.notebook?.name.orEmpty()
            if (nbName.isNotEmpty()) {
                Text(
                    nbName,
                    color = C.muted,
                    fontSize = 12.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
            }
            if (run.runtime != null) {
                if (nbName.isNotEmpty()) {
                    Text("  ·  ", color = C.faint, fontSize = 12.sp)
                }
                Icon(
                    runtimeKindIcon(run.runtime.kind),
                    contentDescription = runtimeKindLabel(run.runtime.kind),
                    tint = C.muted,
                    modifier = Modifier.size(13.dp),
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    run.runtime.name,
                    color = C.muted,
                    fontSize = 12.5.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.weight(1f))
            if (run.isActive && run.progress != null && run.progress.cells > 0) {
                Text(
                    "cell ${run.progress.cell}/${run.progress.cells}",
                    fontFamily = Mono,
                    fontSize = 11.5.sp,
                    color = C.accent,
                )
                if (dur.isNotEmpty()) Spacer(Modifier.width(8.dp))
            }
            if (dur.isNotEmpty()) {
                Text(dur, fontFamily = Mono, fontSize = 11.5.sp, color = C.muted)
            }
        }

        // Progress bar while running/starting
        if (run.isActive && run.progress != null && run.progress.cells > 0) {
            Spacer(Modifier.height(8.dp))
            FlatProgressBar(
                fraction = run.progress.cell.toFloat() / run.progress.cells.toFloat(),
                color = statusColor,
                height = 3.dp,
            )
        }

        // Headline metrics or error snippet
        if (run.status == "failed" && !run.error.isNullOrBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(
                run.error.lineSequence().firstOrNull { it.isNotBlank() }.orEmpty().trim(),
                color = C.failed,
                fontFamily = Mono,
                fontSize = 11.5.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        } else if (headlines.isNotEmpty()) {
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((k, v) in headlines) {
                    Row(
                        Modifier
                            .clip(ChipRadius)
                            .background(C.raised)
                            .border(1.dp, C.line, ChipRadius)
                            .padding(horizontal = 7.dp, vertical = 3.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(k, color = C.muted, fontFamily = Mono, fontSize = 11.sp)
                        Spacer(Modifier.width(5.dp))
                        Text(formatMetric(v), color = C.text, fontFamily = Mono, fontSize = 11.5.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}
