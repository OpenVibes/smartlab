package com.openvibes.smartlab.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Inventory2
import androidx.compose.material.icons.outlined.Label
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.LabModel
import com.openvibes.smartlab.MediaHelper
import com.openvibes.smartlab.ModelVersion
import com.openvibes.smartlab.Screen
import com.openvibes.smartlab.formatMetric
import com.openvibes.smartlab.formatSize
import com.openvibes.smartlab.headlineMetrics
import com.openvibes.smartlab.shortTime

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ModelsScreen(model: AppModel) {
    LaunchedEffect(Unit) {
        if (model.models.isEmpty()) model.refreshModels(silent = false)
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            RootTopBar(
                title = "Models",
                onSettings = { model.open(Screen.Settings) },
            )
        },
        bottomBar = {
            BottomNav(
                active = Screen.Models,
                activeRunsCount = model.activeRunsCount,
                onSelect = { model.switchTab(it) },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            model.modelsError?.let { ErrorBanner(it, onRetry = { model.refreshModels() }) }

            PullToRefreshBox(
                isRefreshing = model.loadingModels,
                onRefresh = { model.refreshModels(silent = false) },
                modifier = Modifier.fillMaxSize(),
            ) {
                if (model.models.isEmpty() && !model.loadingModels) {
                    LazyColumn(Modifier.fillMaxSize()) {
                        item { EmptyState("No saved models", "Call lab.save_model() in a notebook run to register versions here.") }
                    }
                } else {
                    LazyColumn(
                        Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        items(model.models, key = { it.id }) { m ->
                            ModelRowCard(m = m, onClick = { model.openModel(m.name) })
                        }
                        item { Spacer(Modifier.height(12.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun ModelRowCard(m: LabModel, onClick: () -> Unit) {
    val latestStage = m.latest?.stage.orEmpty()
    val metrics = remember(m.latest?.metrics) { headlineMetrics(m.latest?.metrics.orEmpty(), 2) }

    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, C.line, CardRadius)
            .clickable(onClick = onClick)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.Inventory2, contentDescription = null, tint = C.accent, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
            Text(
                m.name,
                color = C.text,
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (latestStage.isNotEmpty()) {
                val col = C.stageColor(latestStage)
                Pill(
                    text = latestStage,
                    color = col,
                    bg = C.stageSoft(latestStage),
                    border = col.copy(alpha = 0.45f),
                    mono = true,
                )
            }
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            m.project?.name?.takeIf { it.isNotEmpty() }?.let { proj ->
                Text(proj, color = C.muted, fontSize = 12.5.sp)
                Text("  ·  ", color = C.faint, fontSize = 12.sp)
            }
            Text(
                if (m.versions == 1) "1 version" else "${m.versions} versions",
                fontFamily = Mono,
                fontSize = 12.sp,
                color = C.muted,
            )
            Spacer(Modifier.weight(1f))
            Text(formatSize(m.size), fontFamily = Mono, fontSize = 11.5.sp, color = C.faint)
        }

        if (metrics.isNotEmpty()) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((k, v) in metrics) {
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

@Composable
fun ModelDetailScreen(model: AppModel, ref: String) {
    val context = LocalContext.current
    val detail = model.modelDetails[ref] ?: model.models.firstOrNull { it.name == ref || it.id.toString() == ref }
    var stageTarget by remember { mutableStateOf<ModelVersion?>(null) }

    LaunchedEffect(ref) {
        model.loadModelDetail(ref)
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            DetailTopBar(
                title = detail?.name ?: ref,
                subtitle = detail?.project?.name.orEmpty(),
                onBack = { model.back() },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            model.modelDetailError?.let { ErrorBanner(it, onRetry = { model.loadModelDetail(ref) }) }

            if (detail == null) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    if (model.loadingModelDetail) CircularProgressIndicator(color = C.accent)
                    else EmptyState("Model not found")
                }
                return@Column
            }

            val versions = detail.allVersions.ifEmpty { listOfNotNull(detail.latest) }

            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "summary") {
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(CardRadius)
                            .background(C.surface)
                            .border(1.dp, C.line, CardRadius)
                            .padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        if (detail.description.isNotBlank()) {
                            Text(detail.description, color = C.text, fontSize = 13.5.sp)
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text("${detail.versions} versions", fontFamily = Mono, fontSize = 12.sp, color = C.muted)
                            Text("Total ${formatSize(detail.size)}", fontFamily = Mono, fontSize = 12.sp, color = C.muted)
                        }
                    }
                }

                item(key = "versions_kicker") {
                    Kicker("Versions", modifier = Modifier.padding(top = 4.dp))
                }

                items(versions, key = { it.id }) { v ->
                    ModelVersionCard(
                        modelName = detail.name,
                        v = v,
                        onOpenRun = { runId -> model.openRun(runId) },
                        onPickStage = { stageTarget = v },
                        onDownloadZip = {
                            val api = model.api() ?: return@ModelVersionCard
                            val ok = MediaHelper.enqueueDownload(
                                context = context,
                                url = api.modelVersionDownloadUrl(v.id),
                                authHeader = api.authHeader(),
                                filename = "${detail.name}-v${v.version}.zip",
                                title = "${detail.name} v${v.version}",
                            )
                            model.say(if (ok) "Downloading ${detail.name}-v${v.version}.zip" else "Couldn't start download")
                        },
                    )
                }
                item { Spacer(Modifier.height(16.dp)) }
            }
        }
    }

    stageTarget?.let { ver ->
        StagePickerSheet(
            version = ver,
            onPick = { stage ->
                stageTarget = null
                model.setModelVersionStage(ref, ver.id, stage)
            },
            onDismiss = { stageTarget = null },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ModelVersionCard(
    modelName: String,
    v: ModelVersion,
    onOpenRun: (Long) -> Unit,
    onPickStage: () -> Unit,
    onDownloadZip: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, if (v.stage == "best") C.mint.copy(alpha = 0.45f) else C.line, CardRadius)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("v${v.version}", fontFamily = Mono, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = C.text)
            if (v.stage.isNotEmpty()) {
                Spacer(Modifier.width(8.dp))
                val col = C.stageColor(v.stage)
                Pill(v.stage, color = col, bg = C.stageSoft(v.stage), border = col.copy(alpha = 0.45f), mono = true)
            }
            if (v.framework.isNotBlank()) {
                Spacer(Modifier.width(8.dp))
                Pill(v.framework, mono = true)
            }
            Spacer(Modifier.weight(1f))
            Text(shortTime(v.createdAt), fontFamily = Mono, fontSize = 11.sp, color = C.faint)
        }

        // Run link
        if (v.runId != null && v.run != null) {
            Row(
                Modifier
                    .clip(ChipRadius)
                    .background(C.bg)
                    .border(1.dp, C.line, ChipRadius)
                    .clickable { onOpenRun(v.runId) }
                    .padding(horizontal = 10.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(runtimeKindIcon(v.run.kind), contentDescription = null, tint = C.accent, modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(6.dp))
                Text(
                    "Run #${v.run.number} · ${v.run.runtime}",
                    color = C.accent,
                    fontFamily = Mono,
                    fontSize = 12.sp,
                )
            }
        }

        if (v.note.isNotBlank()) {
            Text(v.note, color = C.muted, fontSize = 13.sp)
        }

        // Metrics
        if (v.metrics.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for ((k, value) in v.metrics) {
                    Row(
                        Modifier
                            .clip(ChipRadius)
                            .background(C.raised)
                            .border(1.dp, C.line, ChipRadius)
                            .padding(horizontal = 7.dp, vertical = 3.dp),
                    ) {
                        Text(k, color = C.muted, fontFamily = Mono, fontSize = 11.sp)
                        Spacer(Modifier.width(5.dp))
                        Text(formatMetric(value), color = C.text, fontFamily = Mono, fontSize = 11.5.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }

        // Files list
        if (v.files.isNotEmpty()) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(ChipRadius)
                    .background(C.bg)
                    .border(1.dp, C.line, ChipRadius)
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                for (f in v.files) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(f.path, fontFamily = Mono, fontSize = 11.5.sp, color = C.text, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Spacer(Modifier.width(8.dp))
                        Text(formatSize(f.size), fontFamily = Mono, fontSize = 11.sp, color = C.faint)
                    }
                }
            }
        }

        // Actions: Set stage + Download zip
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(
                onClick = onPickStage,
                shape = ChipRadius,
                border = androidx.compose.foundation.BorderStroke(1.dp, C.line2),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = C.text),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Icon(Icons.Outlined.Label, contentDescription = null, modifier = Modifier.size(15.dp))
                Spacer(Modifier.width(6.dp))
                Text("Stage", fontSize = 12.5.sp)
            }
            OutlinedButton(
                onClick = onDownloadZip,
                shape = ChipRadius,
                border = androidx.compose.foundation.BorderStroke(1.dp, C.accent.copy(alpha = 0.55f)),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = C.accent),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Icon(Icons.Outlined.Download, contentDescription = null, modifier = Modifier.size(15.dp))
                Spacer(Modifier.width(6.dp))
                Text("Download zip (${formatSize(v.size)})", fontSize = 12.5.sp)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun StagePickerSheet(
    version: ModelVersion,
    onPick: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val stages = listOf(
        "best" to "Best (production / top model)",
        "candidate" to "Candidate (under evaluation)",
        "archived" to "Archived",
        "" to "Clear stage",
    )
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = C.surface,
        contentColor = C.text,
        shape = RoundedCornerShape(topStart = 12.dp, topEnd = 12.dp),
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(bottom = 16.dp)) {
            Kicker("Set stage for v${version.version}", modifier = Modifier.padding(horizontal = 20.dp, vertical = 8.dp))
            for ((value, label) in stages) {
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clickable { onPick(value) }
                        .padding(horizontal = 20.dp, vertical = 14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (value.isNotEmpty()) {
                        StatusDot(color = C.stageColor(value), size = 8.dp)
                        Spacer(Modifier.width(12.dp))
                    }
                    Text(label, color = C.text, fontSize = 14.5.sp, modifier = Modifier.weight(1f))
                    if (version.stage == value) {
                        Icon(Icons.Outlined.Check, contentDescription = "Selected", tint = C.accent, modifier = Modifier.size(18.dp))
                    }
                }
                if (value == "archived") HorizontalDivider(color = C.line, modifier = Modifier.padding(horizontal = 16.dp))
            }
        }
    }
}
