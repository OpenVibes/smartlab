package com.openvibes.smartlab.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.InsertDriveFile
import androidx.compose.material.icons.outlined.Inventory2
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Replay
import androidx.compose.material.icons.outlined.StarBorder
import androidx.compose.material.icons.outlined.StopCircle
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.Artifact
import com.openvibes.smartlab.CellExec
import com.openvibes.smartlab.LabRun
import com.openvibes.smartlab.MediaHelper
import com.openvibes.smartlab.MetricPoint
import com.openvibes.smartlab.Runtime
import com.openvibes.smartlab.downsampleMetrics
import com.openvibes.smartlab.formatDuration
import com.openvibes.smartlab.formatMetric
import com.openvibes.smartlab.formatSize
import com.openvibes.smartlab.nearestMetricPoint
import com.openvibes.smartlab.niceAxisScale
import com.openvibes.smartlab.stripAnsi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val RUN_TABS = listOf("Charts", "Cells", "Files", "Params")

@Composable
fun RunDetailScreen(model: AppModel, runId: Long) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val run = model.runDetails[runId] ?: model.runs.firstOrNull { it.id == runId }
    val execs = model.runExecs[runId].orEmpty()
    val metrics = model.runMetrics[runId].orEmpty()

    var selectedTab by remember { mutableIntStateOf(0) }
    var showRerunSheet by remember { mutableStateOf(false) }
    var editingNotes by remember { mutableStateOf(false) }
    var fullscreenBitmap by remember { mutableStateOf<Pair<String, Bitmap>?>(null) }
    var textPreview by remember { mutableStateOf<Pair<Artifact, String>?>(null) }
    var loadingPreview by remember { mutableStateOf(false) }

    LaunchedEffect(runId) {
        model.loadRunDetail(runId)
        if (model.runtimes.isEmpty()) model.refreshRuntimes(silent = true)
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            DetailTopBar(
                title = run?.let { "#${it.number} ${it.displayTitle}" } ?: "Run #$runId",
                subtitle = run?.project?.name.orEmpty(),
                onBack = { model.back() },
                actions = {
                    if (run != null) {
                        if (!run.external?.url.isNullOrBlank()) {
                            IconButton(onClick = { openWeb(context, run.external!!.url) }) {
                                Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = "Open on Kaggle", tint = C.accent)
                            }
                        }
                        IconButton(onClick = { model.toggleStar(run) }) {
                            Icon(
                                if (run.starred) Icons.Rounded.Star else Icons.Outlined.StarBorder,
                                contentDescription = if (run.starred) "Unstar" else "Star",
                                tint = if (run.starred) C.amber else C.muted,
                            )
                        }
                        IconButton(onClick = { model.loadRunDetail(runId, silent = false) }) {
                            Icon(Icons.Outlined.Refresh, contentDescription = "Refresh", tint = C.muted)
                        }
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            model.runDetailError?.let { ErrorBanner(it, onRetry = { model.loadRunDetail(runId) }) }

            if (run == null) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    if (model.loadingRunDetail) CircularProgressIndicator(color = C.accent)
                    else EmptyState("Run not found")
                }
                return@Column
            }

            // Tab bar
            val metricsCount = metrics.size
            val execsCount = execs.size
            val filesCount = run.artifacts.size
            val paramsCount = (run.params.keys + run.loggedParams.keys).size

            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 28.dp),
            ) {
                item(key = "header") {
                    RunHeaderSection(
                        run = run,
                        onCancel = { model.cancelRun(run.id) },
                        onRerun = {
                            model.refreshRuntimes(silent = true)
                            showRerunSheet = true
                        },
                        onEditNotes = { editingNotes = true },
                        onOpenExternal = { url -> openWeb(context, url) },
                        onOpenNotebook = { nbId -> model.openNotebook(nbId) },
                    )
                }

                item(key = "tabs") {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        val counts = listOf(metricsCount, execsCount, filesCount, paramsCount)
                        RUN_TABS.forEachIndexed { idx, label ->
                            val suffix = if (counts[idx] > 0) " (${counts[idx]})" else ""
                            FilterChipFlat(
                                label = label + suffix,
                                selected = selectedTab == idx,
                                onClick = { selectedTab = idx },
                            )
                        }
                    }
                }

                when (selectedTab) {
                    0 -> {
                        if (metrics.isEmpty()) {
                            item(key = "charts_empty") {
                                EmptyState("No metrics logged", "Call lab.log(step=..., loss=...) in your notebook.")
                            }
                        } else {
                            items(metrics.entries.toList(), key = { "chart_${it.key}" }) { (metricName, points) ->
                                MetricChartCard(
                                    name = metricName,
                                    points = points,
                                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                                )
                            }
                        }
                    }
                    1 -> {
                        if (execs.isEmpty()) {
                            item(key = "cells_empty") {
                                EmptyState("No cell executions recorded yet")
                            }
                        } else {
                            items(execs, key = { "exec_${it.id}" }) { exec ->
                                ExecCard(
                                    exec = exec,
                                    onImageTap = { bmp -> fullscreenBitmap = ("Cell ${exec.index + 1}" to bmp) },
                                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                                )
                            }
                        }
                    }
                    2 -> {
                        if (run.models.isNotEmpty()) {
                            item(key = "run_models") {
                                Column(Modifier.padding(horizontal = 16.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Kicker("Saved models")
                                    for (m in run.models) {
                                        Row(
                                            Modifier
                                                .fillMaxWidth()
                                                .clip(CardRadius)
                                                .background(C.surface)
                                                .border(1.dp, C.line, CardRadius)
                                                .clickable { model.openModel(m.name) }
                                                .padding(12.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Icon(Icons.Outlined.Inventory2, contentDescription = null, tint = C.accent, modifier = Modifier.size(18.dp))
                                            Spacer(Modifier.width(10.dp))
                                            Text(m.name, color = C.text, fontSize = 14.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                                            Pill("v${m.version}", color = C.mint, bg = C.mintSoft, border = C.mint.copy(alpha = 0.4f), mono = true)
                                        }
                                    }
                                }
                            }
                        }
                        if (run.artifacts.isEmpty()) {
                            item(key = "files_empty") {
                                EmptyState("No files saved", "Files saved with lab.save() or lab.figure() appear here.")
                            }
                        } else {
                            item(key = "files_kicker") {
                                Kicker("Artifacts", modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 2.dp))
                            }
                            items(run.artifacts, key = { "art_${it.id}_${it.path}" }) { art ->
                                ArtifactRow(
                                    artifact = art,
                                    onOpen = {
                                        val api = model.api() ?: return@ArtifactRow
                                        when {
                                            art.isImage -> {
                                                loadingPreview = true
                                                scope.launch {
                                                    try {
                                                        val bytes = api.runFileBytes(run.id, art.path)
                                                        val bmp = withContext(Dispatchers.Default) { MediaHelper.decodeBytes(bytes) }
                                                        if (bmp != null) fullscreenBitmap = art.name to bmp
                                                        else model.say("Couldn't decode image")
                                                    } catch (e: Exception) {
                                                        model.say(e.message ?: "Couldn't load image")
                                                    } finally {
                                                        loadingPreview = false
                                                    }
                                                }
                                            }
                                            art.isText -> {
                                                loadingPreview = true
                                                scope.launch {
                                                    try {
                                                        val bytes = api.runFileBytes(run.id, art.path, maxBytes = 2L shl 20)
                                                        textPreview = art to bytes.toString(Charsets.UTF_8)
                                                    } catch (e: Exception) {
                                                        model.say(e.message ?: "Couldn't open file")
                                                    } finally {
                                                        loadingPreview = false
                                                    }
                                                }
                                            }
                                            else -> {
                                                val ok = MediaHelper.enqueueDownload(
                                                    context = context,
                                                    url = api.runFileUrl(run.id, art.path, download = true),
                                                    authHeader = api.authHeader(),
                                                    filename = art.name,
                                                    title = art.path,
                                                )
                                                model.say(if (ok) "Downloading ${art.name}" else "Couldn't start download")
                                            }
                                        }
                                    },
                                    onDownload = {
                                        val api = model.api() ?: return@ArtifactRow
                                        val ok = MediaHelper.enqueueDownload(
                                            context = context,
                                            url = api.runFileUrl(run.id, art.path, download = true),
                                            authHeader = api.authHeader(),
                                            filename = art.name,
                                            title = art.path,
                                        )
                                        model.say(if (ok) "Downloading ${art.name}" else "Couldn't start download")
                                    },
                                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                                )
                            }
                        }
                    }
                    3 -> {
                        item(key = "params_section") {
                            ParamsSection(run = run)
                        }
                    }
                }
            }
        }
    }

    if (loadingPreview) {
        Dialog(onDismissRequest = {}) {
            Box(
                Modifier
                    .clip(CardRadius)
                    .background(C.raised)
                    .border(1.dp, C.line, CardRadius)
                    .padding(20.dp),
                contentAlignment = Alignment.Center,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(color = C.accent, strokeWidth = 2.dp, modifier = Modifier.size(20.dp))
                    Spacer(Modifier.width(12.dp))
                    Text("Loading file…", color = C.text, fontSize = 14.sp)
                }
            }
        }
    }

    fullscreenBitmap?.let { (title, bmp) ->
        FullscreenImageDialog(title = title, bitmap = bmp, onDismiss = { fullscreenBitmap = null })
    }

    textPreview?.let { (art, content) ->
        TextArtifactDialog(
            artifact = art,
            content = content,
            onDownload = {
                val api = model.api()
                if (api != null && run != null) {
                    val ok = MediaHelper.enqueueDownload(
                        context,
                        api.runFileUrl(run.id, art.path, download = true),
                        api.authHeader(),
                        art.name,
                        art.path,
                    )
                    model.say(if (ok) "Downloading ${art.name}" else "Couldn't start download")
                }
            },
            onDismiss = { textPreview = null },
        )
    }

    if (editingNotes && run != null) {
        NotesDialog(
            initial = run.notes,
            onSave = { updated ->
                editingNotes = false
                model.saveRunNotes(run.id, updated)
            },
            onDismiss = { editingNotes = false },
        )
    }

    if (showRerunSheet && run != null) {
        RerunRuntimeSheet(
            runtimes = model.runtimes,
            defaultRuntimeId = run.runtime?.id,
            onPick = { rt ->
                showRerunSheet = false
                model.rerun(run.id, rt.id)
            },
            onDismiss = { showRerunSheet = false },
        )
    }
}

@Composable
private fun RunHeaderSection(
    run: LabRun,
    onCancel: () -> Unit,
    onRerun: () -> Unit,
    onEditNotes: () -> Unit,
    onOpenExternal: (String) -> Unit,
    onOpenNotebook: (Long) -> Unit,
) {
    val statusColor = C.runStatusColor(run.status)
    val dur = formatDuration(run.durationS)

    Column(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .clip(CardRadius)
                .background(C.surface)
                .border(1.dp, C.line, CardRadius)
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(color = statusColor, pulsing = run.isRunning, size = 9.dp)
                Spacer(Modifier.width(8.dp))
                Pill(
                    text = run.status.uppercase(),
                    color = statusColor,
                    bg = C.runStatusSoft(run.status),
                    border = statusColor.copy(alpha = 0.4f),
                    mono = true,
                )
                Spacer(Modifier.weight(1f))
                if (dur.isNotEmpty()) {
                    Text(dur, fontFamily = Mono, fontSize = 12.5.sp, color = C.text)
                }
            }

            // Notebook & runtime
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                run.notebook?.let { nb ->
                    Text(
                        nb.name,
                        color = C.accent,
                        fontSize = 13.5.sp,
                        fontWeight = FontWeight.Medium,
                        modifier = Modifier.clickable { onOpenNotebook(nb.id) },
                    )
                }
                run.runtime?.let { rt ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(runtimeKindIcon(rt.kind), contentDescription = null, tint = C.muted, modifier = Modifier.size(14.dp))
                        Spacer(Modifier.width(4.dp))
                        Text(rt.name, color = C.muted, fontSize = 13.sp)
                    }
                }
            }

            // Progress bar
            if (run.progress != null && run.progress.cells > 0) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(
                            "Cell ${run.progress.cell} of ${run.progress.cells}",
                            fontFamily = Mono,
                            fontSize = 11.5.sp,
                            color = C.muted,
                        )
                        val pct = ((run.progress.cell * 100) / run.progress.cells).coerceIn(0, 100)
                        Text("$pct%", fontFamily = Mono, fontSize = 11.5.sp, color = statusColor)
                    }
                    FlatProgressBar(
                        fraction = run.progress.cell.toFloat() / run.progress.cells.toFloat(),
                        color = statusColor,
                        height = 5.dp,
                    )
                }
            }

            // Error box
            if (!run.error.isNullOrBlank()) {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .clip(ChipRadius)
                        .background(C.failedSoft)
                        .border(1.dp, C.failed.copy(alpha = 0.45f), ChipRadius)
                        .padding(10.dp)
                ) {
                    SelectionContainer {
                        Text(stripAnsi(run.error), color = C.failed, fontFamily = Mono, fontSize = 12.sp, lineHeight = 17.sp)
                    }
                }
            }

            // Actions row
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (run.isActive) {
                    OutlinedButton(
                        onClick = onCancel,
                        shape = ChipRadius,
                        border = androidx.compose.foundation.BorderStroke(1.dp, C.failed.copy(alpha = 0.6f)),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = C.failed),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                    ) {
                        Icon(Icons.Outlined.StopCircle, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Cancel", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    }
                }
                if (run.notebook != null) {
                    Button(
                        onClick = onRerun,
                        shape = ChipRadius,
                        colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 6.dp),
                    ) {
                        Icon(Icons.Outlined.Replay, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Re-run", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
                if (!run.external?.url.isNullOrBlank()) {
                    OutlinedButton(
                        onClick = { onOpenExternal(run.external!!.url) },
                        shape = ChipRadius,
                        border = androidx.compose.foundation.BorderStroke(1.dp, C.line2),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = C.text),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                    ) {
                        Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = null, modifier = Modifier.size(15.dp))
                        Spacer(Modifier.width(5.dp))
                        Text("Open on Kaggle", fontSize = 12.5.sp)
                    }
                }
            }
        }

        // Editable notes card
        Column(
            Modifier
                .fillMaxWidth()
                .clip(CardRadius)
                .background(C.surface)
                .border(1.dp, C.line, CardRadius)
                .clickable(onClick = onEditNotes)
                .padding(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Kicker("Notes", modifier = Modifier.weight(1f))
                Icon(Icons.Outlined.Edit, contentDescription = "Edit notes", tint = C.muted, modifier = Modifier.size(15.dp))
            }
            Spacer(Modifier.height(6.dp))
            if (run.notes.isBlank()) {
                Text("Tap to add notes about this run…", color = C.faint, fontSize = 13.sp)
            } else {
                MarkdownView(run.notes, color = C.text)
            }
        }
    }
}

@Composable
private fun MetricChartCard(
    name: String,
    points: List<MetricPoint>,
    modifier: Modifier = Modifier,
) {
    val plotted = remember(points) { downsampleMetrics(points, 180) }
    val xMin = remember(plotted) { plotted.minOfOrNull { it.step } ?: 0.0 }
    val xMax = remember(plotted) {
        val raw = plotted.maxOfOrNull { it.step } ?: 1.0
        if (raw <= xMin) xMin + 1.0 else raw
    }
    val yScale = remember(plotted) {
        val lo = plotted.minOfOrNull { it.value } ?: 0.0
        val hi = plotted.maxOfOrNull { it.value } ?: 1.0
        niceAxisScale(lo, hi, targetTicks = 4)
    }

    var scrubbed by remember(name) { mutableStateOf<MetricPoint?>(null) }
    val activePoint = scrubbed ?: plotted.lastOrNull()

    Column(
        modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, C.line, CardRadius)
            .padding(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(name, color = C.text, fontFamily = Mono, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            if (activePoint != null) {
                val stepStr = if (activePoint.step == activePoint.step.toLong().toDouble()) {
                    activePoint.step.toLong().toString()
                } else {
                    formatMetric(activePoint.step)
                }
                Text(
                    "step $stepStr · ${formatMetric(activePoint.value)}",
                    fontFamily = Mono,
                    fontSize = 12.sp,
                    color = if (scrubbed != null) C.accent else C.muted,
                )
            }
        }
        Spacer(Modifier.height(10.dp))

        Row(Modifier.fillMaxWidth().height(150.dp)) {
            // Y-axis tick labels
            Column(
                Modifier.width(52.dp).height(150.dp).padding(end = 6.dp, top = 2.dp, bottom = 14.dp),
                verticalArrangement = Arrangement.SpaceBetween,
                horizontalAlignment = Alignment.End,
            ) {
                val topLabel = yScale.ticks.lastOrNull() ?: yScale.max
                val midLabel = (yScale.min + yScale.max) / 2.0
                val botLabel = yScale.ticks.firstOrNull() ?: yScale.min
                Text(formatMetric(topLabel), fontFamily = Mono, fontSize = 10.sp, color = C.faint, maxLines = 1)
                Text(formatMetric(midLabel), fontFamily = Mono, fontSize = 10.sp, color = C.faint, maxLines = 1)
                Text(formatMetric(botLabel), fontFamily = Mono, fontSize = 10.sp, color = C.faint, maxLines = 1)
            }

            Column(Modifier.weight(1f)) {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .pointerInput(plotted, xMin, xMax) {
                            detectTapGestures { offset ->
                                val frac = (offset.x / size.width.coerceAtLeast(1)).coerceIn(0f, 1f)
                                val target = xMin + frac * (xMax - xMin)
                                scrubbed = nearestMetricPoint(plotted, target)
                            }
                        }
                        .pointerInput(plotted, xMin, xMax) {
                            detectHorizontalDragGestures(
                                onHorizontalDrag = { change, _ ->
                                    val frac = (change.position.x / size.width.coerceAtLeast(1)).coerceIn(0f, 1f)
                                    val target = xMin + frac * (xMax - xMin)
                                    scrubbed = nearestMetricPoint(plotted, target)
                                },
                            )
                        }
                ) {
                    Canvas(Modifier.fillMaxSize()) {
                        val w = size.width
                        val h = size.height
                        if (w <= 0f || h <= 0f) return@Canvas
                        val ySpan = (yScale.max - yScale.min).coerceAtLeast(1e-12)
                        val xSpan = (xMax - xMin).coerceAtLeast(1e-12)

                        fun xOf(step: Double): Float = (((step - xMin) / xSpan) * w).toFloat().coerceIn(0f, w)
                        fun yOf(value: Double): Float = (h - ((value - yScale.min) / ySpan) * h).toFloat().coerceIn(0f, h)

                        // Horizontal grid lines
                        for (frac in listOf(0f, 0.5f, 1f)) {
                            val y = h * frac
                            drawLine(C.line, Offset(0f, y), Offset(w, y), strokeWidth = 1.dp.toPx())
                        }

                        if (plotted.size == 1) {
                            val p = plotted.first()
                            drawCircle(C.accent, radius = 4.dp.toPx(), center = Offset(w / 2f, yOf(p.value)))
                        } else if (plotted.size > 1) {
                            val path = Path()
                            plotted.forEachIndexed { idx, p ->
                                val px = xOf(p.step)
                                val py = yOf(p.value)
                                if (idx == 0) path.moveTo(px, py) else path.lineTo(px, py)
                            }
                            drawPath(
                                path = path,
                                color = C.accent,
                                style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round),
                            )
                        }

                        // Scrubbing crosshair & dot
                        scrubbed?.let { sp ->
                            val sx = xOf(sp.step)
                            val sy = yOf(sp.value)
                            drawLine(C.line2, Offset(sx, 0f), Offset(sx, h), strokeWidth = 1.dp.toPx())
                            drawCircle(C.bg, radius = 5.dp.toPx(), center = Offset(sx, sy))
                            drawCircle(C.accent, radius = 3.5.dp.toPx(), center = Offset(sx, sy))
                        }
                    }
                }
                // X-axis endpoints
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(formatMetric(xMin), fontFamily = Mono, fontSize = 10.sp, color = C.faint)
                    Text(
                        if (scrubbed != null) "tap/drag to scrub" else "${points.size} pts",
                        fontFamily = Mono,
                        fontSize = 10.sp,
                        color = C.faint,
                    )
                    Text(formatMetric(xMax), fontFamily = Mono, fontSize = 10.sp, color = C.faint)
                }
            }
        }
    }
}

@Composable
private fun ExecCard(
    exec: CellExec,
    onImageTap: (Bitmap) -> Unit,
    modifier: Modifier = Modifier,
) {
    val lines = remember(exec.code) { exec.code.lines() }
    var expanded by remember(exec.id) { mutableStateOf(false) }
    val statusColor = C.runStatusColor(exec.status)

    Column(
        modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, if (exec.status == "error") C.failed.copy(alpha = 0.4f) else C.line, CardRadius)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                "[${exec.count ?: (exec.index + 1)}]",
                fontFamily = Mono,
                fontSize = 12.sp,
                color = C.muted,
                fontWeight = FontWeight.Medium,
            )
            Spacer(Modifier.width(8.dp))
            Pill(
                text = exec.status,
                color = statusColor,
                bg = C.runStatusSoft(exec.status),
                border = statusColor.copy(alpha = 0.4f),
                mono = true,
            )
            Spacer(Modifier.weight(1f))
            exec.seconds?.let { sec ->
                if (sec > 0.0) {
                    Text(formatDuration(sec), fontFamily = Mono, fontSize = 11.sp, color = C.muted)
                }
            }
        }

        // Code collapsed to 3 lines by default
        Column(
            Modifier
                .fillMaxWidth()
                .clip(ChipRadius)
                .background(C.bg)
                .border(1.dp, C.line, ChipRadius)
                .clickable(enabled = lines.size > 3) { expanded = !expanded }
                .padding(10.dp)
        ) {
            val shown = if (expanded || lines.size <= 3) exec.code else lines.take(3).joinToString("\n")
            Box(Modifier.horizontalScroll(rememberScrollState())) {
                Text(shown, fontFamily = Mono, fontSize = 12.sp, lineHeight = 17.sp, color = C.text)
            }
            if (lines.size > 3) {
                Spacer(Modifier.height(4.dp))
                Text(
                    if (expanded) "Collapse" else "Show all ${lines.size} lines",
                    color = C.accent,
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }

        if (exec.outputs.isNotEmpty()) {
            OutputsColumn(outputs = exec.outputs, onImageTap = onImageTap)
        }
    }
}

@Composable
private fun ArtifactRow(
    artifact: Artifact,
    onOpen: () -> Unit,
    onDownload: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, C.line, CardRadius)
            .clickable(onClick = onOpen)
            .padding(start = 12.dp, end = 4.dp, top = 10.dp, bottom = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            if (artifact.isImage) Icons.Outlined.Image else Icons.Outlined.InsertDriveFile,
            contentDescription = null,
            tint = if (artifact.isImage) C.accent else C.muted,
            modifier = Modifier.size(19.dp),
        )
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(artifact.path, color = C.text, fontFamily = Mono, fontSize = 12.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(2.dp))
            Text(
                "${formatSize(artifact.size)} · ${artifact.mime.ifEmpty { "file" }}",
                color = C.muted,
                fontFamily = Mono,
                fontSize = 11.sp,
            )
        }
        IconButton(onClick = onDownload) {
            Icon(Icons.Outlined.Download, contentDescription = "Download", tint = C.muted, modifier = Modifier.size(19.dp))
        }
    }
}

@Composable
private fun ParamsSection(run: LabRun) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (run.params.isEmpty() && run.loggedParams.isEmpty() && run.options.isEmpty()) {
            EmptyState("No parameters recorded")
            return
        }
        if (run.params.isNotEmpty()) {
            KeyValueCard("Run parameters", run.params)
        }
        if (run.loggedParams.isNotEmpty()) {
            KeyValueCard("Logged parameters", run.loggedParams)
        }
        if (run.options.isNotEmpty()) {
            KeyValueCard("Runtime options", run.options)
        }
    }
}

@Composable
private fun KeyValueCard(title: String, items: Map<String, String>) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, C.line, CardRadius)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Kicker(title)
        items.entries.forEachIndexed { idx, (k, v) ->
            if (idx > 0) HorizontalDivider(color = C.line)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(k, color = C.muted, fontFamily = Mono, fontSize = 12.5.sp, modifier = Modifier.weight(1f))
                Spacer(Modifier.width(12.dp))
                Text(v, color = C.text, fontFamily = Mono, fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
            }
        }
    }
}

@Composable
private fun NotesDialog(initial: String, onSave: (String) -> Unit, onDismiss: () -> Unit) {
    var draft by remember(initial) { mutableStateOf(initial) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = C.surface,
        titleContentColor = C.text,
        title = { Text("Run notes", fontSize = 16.sp, fontWeight = FontWeight.SemiBold) },
        text = {
            OutlinedTextField(
                value = draft,
                onValueChange = { draft = it },
                placeholder = { Text("Observations, next steps (Markdown supported)", color = C.faint, fontSize = 13.sp) },
                minLines = 4,
                maxLines = 10,
                colors = fieldColors(),
                shape = CardRadius,
                modifier = Modifier.fillMaxWidth(),
            )
        },
        confirmButton = {
            Button(
                onClick = { onSave(draft) },
                shape = ChipRadius,
                colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
            ) {
                Text("Save", fontWeight = FontWeight.SemiBold)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel", color = C.muted) }
        },
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RerunRuntimeSheet(
    runtimes: List<Runtime>,
    defaultRuntimeId: Long?,
    onPick: (Runtime) -> Unit,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = C.surface,
        contentColor = C.text,
        shape = androidx.compose.foundation.shape.RoundedCornerShape(topStart = 12.dp, topEnd = 12.dp),
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Kicker("Re-run on runtime")
            Spacer(Modifier.height(2.dp))
            if (runtimes.isEmpty()) {
                Text("No runtimes available.", color = C.muted, fontSize = 13.5.sp)
            } else {
                for (rt in runtimes) {
                    val reason = rt.offlineReason
                    val runnable = reason == null
                    val isDefault = rt.id == defaultRuntimeId
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(CardRadius)
                            .background(if (isDefault) C.raised else C.bg)
                            .border(1.dp, if (isDefault && runnable) C.accent.copy(alpha = 0.5f) else C.line, CardRadius)
                            .clickable(enabled = runnable) { onPick(rt) }
                            .padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            runtimeKindIcon(rt.kind),
                            contentDescription = null,
                            tint = if (runnable) C.text else C.faint,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text(
                                rt.name + if (isDefault) " (previous)" else "",
                                color = if (runnable) C.text else C.muted,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Medium,
                            )
                            if (reason != null) {
                                Text(reason, color = C.faint, fontSize = 12.sp)
                            } else if (rt.info.gpus.isNotEmpty()) {
                                Text(rt.info.gpus.first().name, color = C.muted, fontSize = 12.sp)
                            }
                        }
                        Pill(
                            text = rt.state,
                            color = C.runtimeStateColor(rt.state),
                            bg = C.runtimeStateSoft(rt.state),
                            border = C.runtimeStateColor(rt.state).copy(alpha = 0.4f),
                            mono = true,
                        )
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
fun FullscreenImageDialog(title: String, bitmap: Bitmap, onDismiss: () -> Unit) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(Modifier.fillMaxSize().background(C.bg)) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(title, color = C.text, fontFamily = Mono, fontSize = 13.sp, modifier = Modifier.weight(1f))
                IconButton(onClick = onDismiss) {
                    Icon(Icons.Outlined.Close, contentDescription = "Close", tint = C.text)
                }
            }
            Box(Modifier.fillMaxSize().padding(12.dp), contentAlignment = Alignment.Center) {
                Image(
                    bitmap = bitmap.asImageBitmap(),
                    contentDescription = title,
                    contentScale = ContentScale.Fit,
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
    }
}

@Composable
private fun TextArtifactDialog(
    artifact: Artifact,
    content: String,
    onDownload: () -> Unit,
    onDismiss: () -> Unit,
) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(Modifier.fillMaxSize().background(C.bg)) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .background(C.surface)
                    .padding(horizontal = 12.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(artifact.name, color = C.text, fontFamily = Mono, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold)
                    Text(formatSize(artifact.size), color = C.muted, fontFamily = Mono, fontSize = 11.sp)
                }
                IconButton(onClick = onDownload) {
                    Icon(Icons.Outlined.Download, contentDescription = "Download", tint = C.accent)
                }
                IconButton(onClick = onDismiss) {
                    Icon(Icons.Outlined.Close, contentDescription = "Close", tint = C.text)
                }
            }
            HorizontalDivider(color = C.line)
            Box(
                Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .horizontalScroll(rememberScrollState())
                    .padding(14.dp)
            ) {
                SelectionContainer {
                    Text(
                        content.take(200_000),
                        fontFamily = Mono,
                        fontSize = 12.sp,
                        lineHeight = 18.sp,
                        color = C.text,
                    )
                }
            }
        }
    }
}
