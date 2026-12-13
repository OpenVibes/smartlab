package com.openvibes.smartlab.ui

import android.graphics.Bitmap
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
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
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
import com.openvibes.smartlab.NbCell
import com.openvibes.smartlab.Notebook
import com.openvibes.smartlab.ParamEntry
import com.openvibes.smartlab.Runtime
import com.openvibes.smartlab.Screen
import com.openvibes.smartlab.parseParamJsonValue
import com.openvibes.smartlab.parseParametersCell
import com.openvibes.smartlab.shortTime

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NotebooksScreen(model: AppModel) {
    LaunchedEffect(Unit) {
        if (model.projects.isEmpty()) model.refreshProjects()
        if (model.notebooks.isEmpty()) model.refreshNotebooks(silent = false)
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            RootTopBar(
                title = "Notebooks",
                onSettings = { model.open(Screen.Settings) },
            )
        },
        bottomBar = {
            BottomNav(
                active = Screen.Notebooks,
                activeRunsCount = model.activeRunsCount,
                onSelect = { model.switchTab(it) },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            // Project chips
            if (model.projects.isNotEmpty()) {
                Row(
                    Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterChipFlat(
                        label = "All projects",
                        selected = model.notebookProjectSlug == null,
                        onClick = { model.setNotebookProjectAndReload(null) },
                    )
                    for (p in model.projects) {
                        FilterChipFlat(
                            label = "${p.name} (${p.notebooks})",
                            selected = model.notebookProjectSlug == p.slug,
                            onClick = { model.setNotebookProjectAndReload(p.slug) },
                        )
                    }
                }
            }

            model.notebooksError?.let { ErrorBanner(it, onRetry = { model.refreshNotebooks() }) }

            PullToRefreshBox(
                isRefreshing = model.loadingNotebooks,
                onRefresh = {
                    model.refreshProjects()
                    model.refreshNotebooks(silent = false)
                },
                modifier = Modifier.fillMaxSize(),
            ) {
                if (model.notebooks.isEmpty() && !model.loadingNotebooks) {
                    LazyColumn(Modifier.fillMaxSize()) {
                        item { EmptyState("No notebooks", "Create or import notebooks in the web app.") }
                    }
                } else {
                    val grouped = remember(model.notebooks) {
                        model.notebooks.groupBy { it.project.name.ifBlank { "Project" } }
                    }
                    LazyColumn(
                        Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        grouped.forEach { (projName, list) ->
                            item(key = "proj_$projName") {
                                Kicker(projName, modifier = Modifier.padding(top = 8.dp, bottom = 2.dp))
                            }
                            items(list, key = { it.id }) { nb ->
                                NotebookRowCard(nb = nb, onClick = { model.openNotebook(nb.id) })
                            }
                        }
                        item { Spacer(Modifier.height(12.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun NotebookRowCard(nb: Notebook, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, C.line, CardRadius)
            .clickable(onClick = onClick)
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Icons.Outlined.Description, contentDescription = null, tint = C.muted, modifier = Modifier.size(19.dp))
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    nb.name,
                    color = C.text,
                    fontSize = 14.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                Spacer(Modifier.width(6.dp))
                Text("r${nb.rev}", fontFamily = Mono, fontSize = 11.sp, color = C.faint)
            }
            Spacer(Modifier.height(4.dp))
            val last = nb.lastRun
            if (last != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    StatusDot(color = C.runStatusColor(last.status), pulsing = last.status == "running", size = 7.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(
                        "#${last.number} ${last.status} · ${last.runtime}",
                        color = C.muted,
                        fontSize = 12.sp,
                        fontFamily = Mono,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            } else {
                Text(
                    "Updated ${shortTime(nb.updatedAt)}",
                    color = C.faint,
                    fontSize = 12.sp,
                    fontFamily = Mono,
                )
            }
        }
    }
}

@Composable
fun NotebookDetailScreen(model: AppModel, notebookId: Long, initialOpenRunJob: Boolean = false) {
    val detail = model.notebookDetails[notebookId]
    var showRunSheet by remember(notebookId, initialOpenRunJob) { mutableStateOf(initialOpenRunJob) }
    var fullscreenBitmap by remember { mutableStateOf<Pair<String, Bitmap>?>(null) }

    LaunchedEffect(notebookId) {
        model.loadNotebookDetail(notebookId)
        model.refreshRuntimes(silent = true)
    }

    val defaultParams = remember(detail) {
        val cells = detail?.doc?.cells.orEmpty()
        val tagged = cells.firstOrNull { it.cellType == "code" && it.tags.any { t -> t.equals("parameters", ignoreCase = true) } }
        if (tagged != null) parseParametersCell(tagged.source) else emptyList()
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            DetailTopBar(
                title = detail?.notebook?.name ?: "Notebook",
                subtitle = detail?.notebook?.let { "${it.project.name} · r${it.rev}" }.orEmpty(),
                onBack = { model.back() },
                actions = {
                    Button(
                        onClick = {
                            model.refreshRuntimes(silent = true)
                            showRunSheet = true
                        },
                        shape = ChipRadius,
                        colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                        modifier = Modifier.padding(end = 4.dp),
                    ) {
                        Icon(Icons.Outlined.PlayArrow, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Run as job", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            model.notebookDetailError?.let { ErrorBanner(it, onRetry = { model.loadNotebookDetail(notebookId) }) }

            if (detail == null) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    if (model.loadingNotebookDetail) CircularProgressIndicator(color = C.accent)
                    else EmptyState("Notebook not found")
                }
                return@Column
            }

            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (detail.doc.cells.isEmpty()) {
                    item { EmptyState("Empty notebook") }
                } else {
                    itemsIndexed(detail.doc.cells, key = { idx, c -> "${idx}_${c.id}" }) { idx, cell ->
                        NotebookCellView(
                            index = idx,
                            cell = cell,
                            onImageTap = { bmp -> fullscreenBitmap = ("Cell ${idx + 1}" to bmp) },
                        )
                    }
                }
                item { Spacer(Modifier.height(24.dp)) }
            }
        }
    }

    if (showRunSheet) {
        RunAsJobSheet(
            notebookName = detail?.notebook?.name ?: "Notebook",
            runtimes = model.runtimes,
            accelerators = model.accelerators,
            preferredRuntimeId = detail?.notebook?.runtimeId,
            initialParams = defaultParams,
            onStart = { runtime, title, params, options ->
                showRunSheet = false
                model.startNotebookRun(notebookId, runtime.id, params, options, title)
            },
            onDismiss = { showRunSheet = false },
        )
    }

    fullscreenBitmap?.let { (title, bmp) ->
        FullscreenImageDialog(title = title, bitmap = bmp, onDismiss = { fullscreenBitmap = null })
    }
}

@Composable
private fun NotebookCellView(
    index: Int,
    cell: NbCell,
    onImageTap: (Bitmap) -> Unit,
) {
    if (cell.cellType == "markdown") {
        Box(
            Modifier
                .fillMaxWidth()
                .clip(CardRadius)
                .background(C.surface)
                .border(1.dp, C.line, CardRadius)
                .padding(14.dp)
        ) {
            MarkdownView(cell.source, color = C.text)
        }
        return
    }

    val isParamsCell = cell.tags.any { it.equals("parameters", ignoreCase = true) }
    Column(
        Modifier
            .fillMaxWidth()
            .clip(CardRadius)
            .background(C.surface)
            .border(1.dp, if (isParamsCell) C.accent.copy(alpha = 0.45f) else C.line, CardRadius)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                cell.executionCount?.let { "[$it]" } ?: "[${index + 1}]",
                fontFamily = Mono,
                fontSize = 11.5.sp,
                color = C.muted,
            )
            if (cell.cellType == "raw") {
                Pill("raw", mono = true)
            }
            for (tag in cell.tags) {
                Pill(
                    text = tag,
                    color = if (tag.equals("parameters", ignoreCase = true)) C.accent else C.muted,
                    bg = if (tag.equals("parameters", ignoreCase = true)) C.accentSoft else C.raised,
                    border = if (tag.equals("parameters", ignoreCase = true)) C.accent.copy(alpha = 0.4f) else C.line,
                    mono = true,
                )
            }
        }
        Box(
            Modifier
                .fillMaxWidth()
                .clip(ChipRadius)
                .background(C.bg)
                .border(1.dp, C.line, ChipRadius)
                .horizontalScroll(rememberScrollState())
                .padding(10.dp)
        ) {
            Text(cell.source, fontFamily = Mono, fontSize = 12.sp, lineHeight = 17.5.sp, color = C.text)
        }
        if (cell.outputs.isNotEmpty()) {
            OutputsColumn(outputs = cell.outputs, onImageTap = onImageTap)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RunAsJobSheet(
    notebookName: String,
    runtimes: List<Runtime>,
    accelerators: List<String>,
    preferredRuntimeId: Long?,
    initialParams: List<ParamEntry>,
    onStart: (Runtime, String, Map<String, Any>, Map<String, Any>) -> Unit,
    onDismiss: () -> Unit,
) {
    var selectedRuntimeId by remember(runtimes, preferredRuntimeId) {
        val preferred = runtimes.firstOrNull { it.id == preferredRuntimeId && it.offlineReason == null }
        val firstOnline = runtimes.firstOrNull { it.offlineReason == null }
        mutableStateOf(preferred?.id ?: firstOnline?.id)
    }
    val selectedRuntime = runtimes.firstOrNull { it.id == selectedRuntimeId }

    var title by remember { mutableStateOf("") }
    val paramRows = remember(initialParams) {
        mutableStateListOf<Pair<String, String>>().apply {
            initialParams.forEach { add(it.name to it.value) }
        }
    }
    var newParamKey by remember { mutableStateOf("") }
    var newParamVal by remember { mutableStateOf("") }

    var kaggleAccel by remember(selectedRuntime?.id) {
        mutableStateOf(selectedRuntime?.configAccelerator?.ifBlank { "gpu-t4" } ?: "gpu-t4")
    }
    var kaggleInternet by remember(selectedRuntime?.id) {
        mutableStateOf(selectedRuntime?.configInternet ?: true)
    }
    var kaggleDatasets by remember(selectedRuntime?.id) {
        mutableStateOf(selectedRuntime?.configDatasets?.joinToString("\n").orEmpty())
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = C.surface,
        contentColor = C.text,
        shape = RoundedCornerShape(topStart = 12.dp, topEnd = 12.dp),
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column {
                Kicker("Run as job")
                Spacer(Modifier.height(2.dp))
                Text(notebookName, color = C.text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
            }

            // Optional title
            OutlinedTextField(
                value = title,
                onValueChange = { title = it },
                label = { Text("Run title (optional)") },
                singleLine = true,
                colors = fieldColors(),
                shape = CardRadius,
                modifier = Modifier.fillMaxWidth(),
            )

            // Runtime picker
            Kicker("Runtime")
            if (runtimes.isEmpty()) {
                Text("No runtimes configured on this server.", color = C.muted, fontSize = 13.sp)
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (rt in runtimes) {
                        val reason = rt.offlineReason
                        val runnable = reason == null
                        val chosen = rt.id == selectedRuntimeId
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .clip(CardRadius)
                                .background(if (chosen) C.accentSoft else C.bg)
                                .border(1.dp, if (chosen) C.accent else C.line, CardRadius)
                                .clickable(enabled = runnable) { selectedRuntimeId = rt.id }
                                .padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                runtimeKindIcon(rt.kind),
                                contentDescription = null,
                                tint = if (!runnable) C.faint else if (chosen) C.accent else C.text,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text(
                                    rt.name,
                                    color = if (runnable) C.text else C.muted,
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Medium,
                                )
                                if (reason != null) {
                                    Text(reason, color = C.faint, fontSize = 11.5.sp)
                                } else if (rt.info.gpus.isNotEmpty()) {
                                    Text(rt.info.gpus.first().name, color = C.muted, fontSize = 11.5.sp)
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
            }

            // Kaggle options
            if (selectedRuntime?.kind == "kaggle") {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(CardRadius)
                        .background(C.bg)
                        .border(1.dp, C.line, CardRadius)
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Kicker("Kaggle options")
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (acc in accelerators) {
                            FilterChipFlat(
                                label = acc,
                                selected = kaggleAccel == acc,
                                onClick = { kaggleAccel = acc },
                            )
                        }
                    }
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("Internet access", color = C.text, fontSize = 13.5.sp, modifier = Modifier.weight(1f))
                        Switch(checked = kaggleInternet, onCheckedChange = { kaggleInternet = it }, colors = switchColors())
                    }
                    OutlinedTextField(
                        value = kaggleDatasets,
                        onValueChange = { kaggleDatasets = it },
                        label = { Text("Datasets (one owner/dataset per line)") },
                        placeholder = { Text("owner/dataset-slug", color = C.faint, fontFamily = Mono, fontSize = 12.5.sp) },
                        minLines = 2,
                        maxLines = 4,
                        colors = fieldColors(),
                        shape = CardRadius,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            // Parameters editor
            Kicker("Parameters")
            if (paramRows.isEmpty()) {
                Text("No parameters cell found. Add overrides below if needed.", color = C.faint, fontSize = 12.5.sp)
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    paramRows.forEachIndexed { idx, (k, v) ->
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(k, fontFamily = Mono, fontSize = 12.5.sp, color = C.muted, modifier = Modifier.width(108.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                            OutlinedTextField(
                                value = v,
                                onValueChange = { paramRows[idx] = k to it },
                                singleLine = true,
                                colors = fieldColors(),
                                shape = ChipRadius,
                                modifier = Modifier.weight(1f),
                            )
                            IconButton(onClick = { paramRows.removeAt(idx) }, modifier = Modifier.size(32.dp)) {
                                Icon(Icons.Outlined.DeleteOutline, contentDescription = "Remove", tint = C.faint, modifier = Modifier.size(18.dp))
                            }
                        }
                    }
                }
            }

            // Add parameter row
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(
                    value = newParamKey,
                    onValueChange = { newParamKey = it },
                    placeholder = { Text("name", color = C.faint, fontFamily = Mono, fontSize = 12.5.sp) },
                    singleLine = true,
                    colors = fieldColors(),
                    shape = ChipRadius,
                    modifier = Modifier.weight(0.42f),
                )
                OutlinedTextField(
                    value = newParamVal,
                    onValueChange = { newParamVal = it },
                    placeholder = { Text("value", color = C.faint, fontFamily = Mono, fontSize = 12.5.sp) },
                    singleLine = true,
                    colors = fieldColors(),
                    shape = ChipRadius,
                    modifier = Modifier.weight(0.45f),
                )
                IconButton(
                    onClick = {
                        val k = newParamKey.trim()
                        if (k.isNotEmpty()) {
                            val idx = paramRows.indexOfFirst { it.first == k }
                            if (idx >= 0) paramRows[idx] = k to newParamVal.trim()
                            else paramRows += k to newParamVal.trim()
                            newParamKey = ""
                            newParamVal = ""
                        }
                    }
                ) {
                    Icon(Icons.Outlined.Add, contentDescription = "Add parameter", tint = C.accent)
                }
            }

            Button(
                onClick = {
                    val rt = selectedRuntime ?: return@Button
                    val paramsMap = LinkedHashMap<String, Any>()
                    for ((k, v) in paramRows) {
                        if (k.isNotBlank()) paramsMap[k.trim()] = parseParamJsonValue(v)
                    }
                    val opts = LinkedHashMap<String, Any>()
                    if (rt.kind == "kaggle") {
                        opts["accelerator"] = kaggleAccel
                        opts["internet"] = kaggleInternet
                        val ds = kaggleDatasets.lines().flatMap { it.split(',') }.map { it.trim() }.filter { it.isNotEmpty() }
                        if (ds.isNotEmpty()) opts["datasets"] = ds
                    }
                    onStart(rt, title, paramsMap, opts)
                },
                enabled = selectedRuntime != null && selectedRuntime.offlineReason == null,
                shape = CardRadius,
                colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
                modifier = Modifier.fillMaxWidth().height(48.dp),
            ) {
                Text("Start run", fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
            }
            Spacer(Modifier.height(10.dp))
        }
    }
}
