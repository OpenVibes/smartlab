package com.openvibes.smartlab

import android.app.Application
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.Call

sealed class Screen {
    data class SignIn(val askNotifications: Boolean = false) : Screen()
    data object Runs : Screen()
    data class RunDetail(val id: Long) : Screen()
    data object Notebooks : Screen()
    data class NotebookDetail(val id: Long, val openRunJob: Boolean = false) : Screen()
    data object Runtimes : Screen()
    data object Models : Screen()
    data class ModelDetail(val ref: String) : Screen()
    data object Settings : Screen()
}

data class Toast(val text: String, val action: String = "", val run: () -> Unit = {})

enum class RunFilter(val label: String) {
    ACTIVE("Active"),
    ALL("All"),
    FAILED("Failed"),
    STARRED("Starred"),
}

class AppModel(app: Application) : AndroidViewModel(app) {
    val store = Store(app)
    val stack = mutableStateListOf<Screen>()
    var toast by mutableStateOf<Toast?>(null)

    // Projects (shared across Runs filter & Notebooks)
    var projects by mutableStateOf<List<Project>>(emptyList())

    // Runs list state
    var runFilter by mutableStateOf(RunFilter.ALL)
    var runProjectSlug by mutableStateOf<String?>(null)
    var runs by mutableStateOf<List<LabRun>>(emptyList())
    var loadingRuns by mutableStateOf(false)
    var runsError by mutableStateOf<String?>(null)

    // Run detail state
    val runDetails = mutableStateMapOf<Long, LabRun>()
    val runExecs = mutableStateMapOf<Long, List<CellExec>>()
    val runMetrics = mutableStateMapOf<Long, Map<String, List<MetricPoint>>>()
    var loadingRunDetail by mutableStateOf(false)
    var runDetailError by mutableStateOf<String?>(null)

    // Notebooks state
    var notebookProjectSlug by mutableStateOf<String?>(null)
    var notebooks by mutableStateOf<List<Notebook>>(emptyList())
    var loadingNotebooks by mutableStateOf(false)
    var notebooksError by mutableStateOf<String?>(null)

    // Notebook detail state
    val notebookDetails = mutableStateMapOf<Long, NotebookDetail>()
    var loadingNotebookDetail by mutableStateOf(false)
    var notebookDetailError by mutableStateOf<String?>(null)

    // Runtimes state
    var runtimes by mutableStateOf<List<Runtime>>(emptyList())
    var accelerators by mutableStateOf<List<String>>(listOf("cpu", "gpu-t4", "tpu-v5e"))
    var loadingRuntimes by mutableStateOf(false)
    var runtimesError by mutableStateOf<String?>(null)

    // Models state
    var models by mutableStateOf<List<LabModel>>(emptyList())
    var loadingModels by mutableStateOf(false)
    var modelsError by mutableStateOf<String?>(null)
    val modelDetails = mutableStateMapOf<String, LabModel>()
    var loadingModelDetail by mutableStateOf(false)
    var modelDetailError by mutableStateOf<String?>(null)

    // Settings state
    var liveMode by mutableStateOf(store.live)
    var notifyFinished by mutableStateOf(store.notifyFinished)
    var notifyFailed by mutableStateOf(store.notifyFailed)

    private var foregroundStreamJob: Job? = null
    @Volatile private var foregroundStreamCall: Call? = null

    val screen: Screen get() = stack.lastOrNull() ?: if (store.signedIn) Screen.Runs else Screen.SignIn()
    val activeRunsCount: Int get() = runs.count { it.isActive }

    init {
        if (store.signedIn) {
            stack += Screen.Runs
            bootstrapSignedIn()
        } else {
            stack += Screen.SignIn()
        }

        // Listen to SSE events from either LiveService or our foreground stream.
        viewModelScope.launch {
            Bus.events.collect { ev -> handleStreamEvent(ev) }
        }
        viewModelScope.launch {
            Bus.refresh.collect {
                if (!store.signedIn) return@collect
                refreshRuns(silent = true)
            }
        }
    }

    private fun bootstrapSignedIn() {
        refreshProjects()
        refreshRuns(silent = false)
        refreshRuntimes(silent = true)
        startForegroundStream()
    }

    /** Keeps SSE open while the app is alive (unless LiveService already holds it). */
    fun startForegroundStream() {
        if (!store.signedIn) return
        if (foregroundStreamJob?.isActive == true) return
        foregroundStreamJob = viewModelScope.launch(Dispatchers.IO) {
            var failures = 0
            while (isActive) {
                if (!store.signedIn) break
                if (LiveService.running.value) {
                    delay(3000)
                    continue
                }
                val api = store.api() ?: break
                var signedOut = false
                try {
                    val call = api.stream()
                    foregroundStreamCall = call
                    call.execute().use { resp ->
                        if (resp.code == 401) {
                            signedOut = true
                        } else if (resp.isSuccessful) {
                            failures = 0
                            val source = resp.body?.source()
                            val parser = SseParser()
                            while (isActive && source != null && !LiveService.running.value) {
                                val line = source.readUtf8Line() ?: break
                                val frame = parser.line(line) ?: continue
                                val ev = Parse.streamEvent(frame.second) ?: continue
                                Bus.emit(ev)
                            }
                        }
                    }
                } catch (_: Exception) {
                } finally {
                    foregroundStreamCall = null
                }
                if (signedOut) {
                    launch(Dispatchers.Main) { forceSignOut("Signed out. Please sign in again.") }
                    break
                }
                failures++
                delay(backoff(failures) * 1000L)
            }
        }
    }

    private fun stopForegroundStream() {
        foregroundStreamCall?.cancel()
        foregroundStreamJob?.cancel()
        foregroundStreamJob = null
    }

    override fun onCleared() {
        stopForegroundStream()
        super.onCleared()
    }

    // ---------------------------------------------------------------- navigation

    fun goRoot(s: Screen) {
        stack.clear()
        stack += s
        updateOpenRunTracking()
    }

    fun open(s: Screen) {
        val top = stack.lastOrNull()
        if (top == s) return
        stack += s
        updateOpenRunTracking()
    }

    fun back(): Boolean {
        if (stack.size <= 1) return false
        stack.removeAt(stack.lastIndex)
        updateOpenRunTracking()
        return true
    }

    private fun updateOpenRunTracking() {
        val s = screen
        Store.openRunId = if (s is Screen.RunDetail) s.id else 0L
    }

    fun openRun(id: Long) {
        open(Screen.RunDetail(id))
        Notify.cancel(getApplication(), id)
        loadRunDetail(id)
    }

    fun openNotebook(id: Long, openRunJob: Boolean = false) {
        open(Screen.NotebookDetail(id, openRunJob))
        loadNotebookDetail(id)
        if (runtimes.isEmpty()) refreshRuntimes(silent = true)
    }

    fun openModel(ref: String) {
        open(Screen.ModelDetail(ref))
        loadModelDetail(ref)
    }

    fun switchTab(tab: Screen) {
        goRoot(tab)
        when (tab) {
            is Screen.Runs -> {
                refreshRuns(silent = runs.isNotEmpty())
                if (projects.isEmpty()) refreshProjects()
            }
            is Screen.Notebooks -> {
                refreshProjects()
                refreshNotebooks(silent = notebooks.isNotEmpty())
            }
            is Screen.Runtimes -> refreshRuntimes(silent = runtimes.isNotEmpty())
            is Screen.Models -> refreshModels(silent = models.isNotEmpty())
            else -> {}
        }
    }

    fun say(text: String, action: String = "", run: () -> Unit = {}) {
        val mine = Toast(text, action, run)
        toast = mine
        viewModelScope.launch {
            delay(if (action.isEmpty()) 3200 else 6500)
            if (toast === mine) toast = null
        }
    }

    fun api(): Api? = store.api()

    private fun onApiError(e: ApiException): String {
        if (e.signedOut) {
            forceSignOut("Signed out. Please sign in again.")
        }
        return e.message ?: "Something went wrong"
    }

    // ---------------------------------------------------------------- auth

    fun completeSignIn(server: String, token: String, user: User, skipNotificationsStep: Boolean = false) {
        val app = getApplication<Application>()
        store.server = server
        store.token = token
        store.email = user.email
        store.name = user.name
        store.role = user.role
        store.resetTracker()
        PollWorker.schedule(app)
        LiveService.apply(app)
        // Seed run tracker from current server state so old runs don't notify.
        viewModelScope.launch { RunWatcher.poll(app) }

        val shouldAsk = !skipNotificationsStep &&
            Build.VERSION.SDK_INT >= 33 &&
            !Notify.allowed(app) &&
            !store.askedNotifications
        if (shouldAsk) {
            goRoot(Screen.SignIn(askNotifications = true))
        } else {
            goRoot(Screen.Runs)
            bootstrapSignedIn()
        }
    }

    fun finishNotificationsStep() {
        store.askedNotifications = true
        goRoot(Screen.Runs)
        bootstrapSignedIn()
    }

    fun signOut() {
        val app = getApplication<Application>()
        val api = store.api()
        viewModelScope.launch {
            try { api?.logout() } catch (_: Exception) {}
        }
        forceSignOut("Signed out")
        PollWorker.cancel(app)
        LiveService.apply(app)
    }

    private fun forceSignOut(reason: String) {
        val app = getApplication<Application>()
        stopForegroundStream()
        store.signOut()
        liveMode = false
        PollWorker.cancel(app)
        LiveService.apply(app)
        projects = emptyList()
        runs = emptyList()
        runDetails.clear()
        runExecs.clear()
        runMetrics.clear()
        notebooks = emptyList()
        notebookDetails.clear()
        runtimes = emptyList()
        models = emptyList()
        modelDetails.clear()
        goRoot(Screen.SignIn())
        if (reason.isNotEmpty()) say(reason)
    }

    // ---------------------------------------------------------------- settings

    fun setLive(on: Boolean) {
        val app = getApplication<Application>()
        store.live = on
        liveMode = on
        LiveService.apply(app)
        if (!on) startForegroundStream()
    }

    fun setNotifyFinishedPref(on: Boolean) {
        store.notifyFinished = on
        notifyFinished = on
    }

    fun setNotifyFailedPref(on: Boolean) {
        store.notifyFailed = on
        notifyFailed = on
    }

    // ---------------------------------------------------------------- data loading

    fun refreshProjects() {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                projects = api.projects()
            } catch (_: ApiException) {
            }
        }
    }

    fun setRunFilterAndReload(filter: RunFilter) {
        runFilter = filter
        refreshRuns(silent = false)
    }

    fun setRunProjectAndReload(slug: String?) {
        runProjectSlug = slug
        refreshRuns(silent = false)
    }

    fun refreshRuns(silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent) loadingRuns = true
        runsError = null
        val filter = runFilter
        val project = runProjectSlug
        viewModelScope.launch {
            try {
                val statusParam = when (filter) {
                    RunFilter.ACTIVE -> "active"
                    RunFilter.FAILED -> "failed"
                    else -> ""
                }
                val starredParam = filter == RunFilter.STARRED
                runs = api.runs(
                    project = project,
                    status = statusParam,
                    starred = starredParam,
                    limit = 80,
                )
            } catch (e: ApiException) {
                runsError = onApiError(e)
            } finally {
                loadingRuns = false
            }
        }
    }

    fun loadRunDetail(id: Long, silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent && runDetails[id] == null) loadingRunDetail = true
        runDetailError = null
        viewModelScope.launch {
            try {
                val r = api.run(id)
                runDetails[id] = r
                upsertRunInList(r)
                launch {
                    try { runExecs[id] = api.runExecs(id) } catch (_: ApiException) {}
                }
                launch {
                    try { runMetrics[id] = api.runMetrics(id) } catch (_: ApiException) {}
                }
            } catch (e: ApiException) {
                runDetailError = onApiError(e)
            } finally {
                loadingRunDetail = false
            }
        }
    }

    fun toggleStar(run: LabRun) {
        val api = store.api() ?: return
        val next = !run.starred
        // Optimistic update
        val patched = run.copy(starred = next)
        runDetails[run.id] = patched
        upsertRunInList(patched)
        viewModelScope.launch {
            try {
                val updated = api.patchRun(run.id, starred = next)
                val merged = runDetails[run.id]?.copy(starred = updated.starred) ?: updated
                runDetails[run.id] = merged
                upsertRunInList(merged)
            } catch (e: ApiException) {
                say(onApiError(e))
                loadRunDetail(run.id, silent = true)
            }
        }
    }

    fun saveRunNotes(runId: Long, notes: String) {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                val updated = api.patchRun(runId, notes = notes)
                val existing = runDetails[runId]
                runDetails[runId] = existing?.copy(notes = updated.notes) ?: updated
                upsertRunInList(runDetails[runId]!!)
                say("Notes saved")
            } catch (e: ApiException) {
                say(onApiError(e))
            }
        }
    }

    fun cancelRun(runId: Long) {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                val updated = api.cancelRun(runId)
                val existing = runDetails[runId]
                runDetails[runId] = existing?.copy(status = updated.status, finishedAt = updated.finishedAt) ?: updated
                upsertRunInList(runDetails[runId]!!)
                say("Run cancelled")
            } catch (e: ApiException) {
                say(onApiError(e))
            }
        }
    }

    fun rerun(runId: Long, runtimeId: Long?) {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                val created = api.rerun(runId, runtimeId = runtimeId)
                upsertRunInList(created)
                say("Started #${created.number}")
                openRun(created.id)
            } catch (e: ApiException) {
                say(onApiError(e))
            }
        }
    }

    fun startNotebookRun(
        notebookId: Long,
        runtimeId: Long,
        params: Map<String, Any>,
        options: Map<String, Any>,
        title: String,
    ) {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                val created = api.startNotebookRun(notebookId, runtimeId, params, options, title)
                upsertRunInList(created)
                say("Started #${created.number}")
                openRun(created.id)
            } catch (e: ApiException) {
                say(onApiError(e))
            }
        }
    }

    fun refreshNotebooks(silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent) loadingNotebooks = true
        notebooksError = null
        val proj = notebookProjectSlug
        viewModelScope.launch {
            try {
                notebooks = api.notebooks(proj)
            } catch (e: ApiException) {
                notebooksError = onApiError(e)
            } finally {
                loadingNotebooks = false
            }
        }
    }

    fun setNotebookProjectAndReload(slug: String?) {
        notebookProjectSlug = slug
        refreshNotebooks(silent = false)
    }

    fun loadNotebookDetail(id: Long) {
        val api = store.api() ?: return
        if (notebookDetails[id] == null) loadingNotebookDetail = true
        notebookDetailError = null
        viewModelScope.launch {
            try {
                notebookDetails[id] = api.notebook(id.toString())
            } catch (e: ApiException) {
                notebookDetailError = onApiError(e)
            } finally {
                loadingNotebookDetail = false
            }
        }
    }

    fun refreshRuntimes(silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent) loadingRuntimes = true
        runtimesError = null
        viewModelScope.launch {
            try {
                val resp = api.runtimes()
                runtimes = resp.runtimes
                accelerators = resp.accelerators
            } catch (e: ApiException) {
                runtimesError = onApiError(e)
            } finally {
                loadingRuntimes = false
            }
        }
    }

    fun refreshModels(silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent) loadingModels = true
        modelsError = null
        viewModelScope.launch {
            try {
                models = api.models()
            } catch (e: ApiException) {
                modelsError = onApiError(e)
            } finally {
                loadingModels = false
            }
        }
    }

    fun loadModelDetail(ref: String, silent: Boolean = false) {
        val api = store.api() ?: return
        if (!silent && modelDetails[ref] == null) loadingModelDetail = true
        modelDetailError = null
        viewModelScope.launch {
            try {
                modelDetails[ref] = api.model(ref)
            } catch (e: ApiException) {
                modelDetailError = onApiError(e)
            } finally {
                loadingModelDetail = false
            }
        }
    }

    fun setModelVersionStage(modelRef: String, versionId: Long, stage: String) {
        val api = store.api() ?: return
        viewModelScope.launch {
            try {
                api.patchModelVersion(versionId, stage = stage)
                loadModelDetail(modelRef, silent = true)
                refreshModels(silent = true)
                say(if (stage.isEmpty()) "Stage cleared" else "Stage set to $stage")
            } catch (e: ApiException) {
                say(onApiError(e))
            }
        }
    }

    // ---------------------------------------------------------------- live SSE handling

    private fun handleStreamEvent(ev: StreamEvent) {
        when (ev) {
            is StreamEvent.RunUpdated -> {
                val r = ev.run
                val prev = runDetails[r.id]
                if (prev != null) {
                    // Preserve full-detail fields if SSE run payload omits them.
                    runDetails[r.id] = r.copy(
                        artifacts = if (r.artifacts.isNotEmpty()) r.artifacts else prev.artifacts,
                        metricKeys = if (r.metricKeys.isNotEmpty()) r.metricKeys else prev.metricKeys,
                        loggedParams = if (r.loggedParams.isNotEmpty()) r.loggedParams else prev.loggedParams,
                        models = if (r.models.isNotEmpty()) r.models else prev.models,
                    )
                }
                upsertRunInList(r)
            }
            is StreamEvent.RunDeleted -> {
                runs = runs.filterNot { it.id == ev.id }
                runDetails.remove(ev.id)
                runExecs.remove(ev.id)
                runMetrics.remove(ev.id)
            }
            is StreamEvent.MetricsAdded -> {
                val current = runMetrics[ev.runId] ?: return
                val updated = LinkedHashMap<String, MutableList<MetricPoint>>()
                current.forEach { (k, v) -> updated[k] = v.toMutableList() }
                for (row in ev.rows) {
                    val list = updated.getOrPut(row.key) { ArrayList() }
                    list += MetricPoint(row.step, row.value)
                }
                runMetrics[ev.runId] = updated
            }
            is StreamEvent.OutputUpdated -> {
                val list = runExecs[ev.runId] ?: return
                val idx = list.indexOfFirst { it.id == ev.execId || (ev.cellId.isNotEmpty() && it.cellId == ev.cellId) }
                if (idx >= 0) {
                    val copy = list.toMutableList()
                    copy[idx] = copy[idx].copy(outputs = ev.outputs)
                    runExecs[ev.runId] = copy
                }
            }
            is StreamEvent.ExecUpdated -> {
                val openId = (screen as? Screen.RunDetail)?.id ?: return
                val list = runExecs[openId] ?: return
                val idx = list.indexOfFirst { it.id == ev.exec.id }
                if (idx >= 0) {
                    val copy = list.toMutableList()
                    copy[idx] = ev.exec.copy(outputs = copy[idx].outputs)
                    runExecs[openId] = copy
                } else {
                    loadRunDetail(openId, silent = true)
                }
            }
            is StreamEvent.ExecsChanged -> {
                if (runExecs.containsKey(ev.runId)) {
                    val api = store.api() ?: return
                    viewModelScope.launch {
                        try { runExecs[ev.runId] = api.runExecs(ev.runId) } catch (_: ApiException) {}
                    }
                }
            }
            is StreamEvent.ArtifactAdded -> {
                if (runDetails.containsKey(ev.runId)) loadRunDetail(ev.runId, silent = true)
            }
            is StreamEvent.StatsUpdated -> {
                runtimes = runtimes.map { rt ->
                    if (rt.id == ev.runtimeId) rt.copy(stats = ev.stats) else rt
                }
            }
            StreamEvent.RuntimesChanged -> refreshRuntimes(silent = true)
            StreamEvent.ProjectsChanged -> refreshProjects()
            is StreamEvent.NotebooksChanged -> if (screen is Screen.Notebooks) refreshNotebooks(silent = true)
            StreamEvent.ModelsChanged -> {
                if (screen is Screen.Models) refreshModels(silent = true)
                (screen as? Screen.ModelDetail)?.let { loadModelDetail(it.ref, silent = true) }
            }
            is StreamEvent.Other -> {}
        }
    }

    private fun upsertRunInList(run: LabRun) {
        val matchesProject = runProjectSlug == null || run.project.slug == runProjectSlug || run.project.id.toString() == runProjectSlug
        val matchesFilter = when (runFilter) {
            RunFilter.ACTIVE -> run.isActive
            RunFilter.ALL -> true
            RunFilter.FAILED -> run.status == "failed"
            RunFilter.STARRED -> run.starred
        }
        val idx = runs.indexOfFirst { it.id == run.id }
        if (!matchesProject || !matchesFilter) {
            if (idx >= 0) runs = runs.filterNot { it.id == run.id }
            return
        }
        runs = if (idx >= 0) {
            runs.toMutableList().also { it[idx] = run }
        } else {
            listOf(run) + runs
        }
    }

    // ---------------------------------------------------------------- debug test hooks

    fun runTestHook(
        server: String?,
        email: String?,
        password: String?,
        open: String?,
        notifyRunId: Long,
    ) {
        if (!BuildConfig.DEBUG) return
        viewModelScope.launch {
            if (!server.isNullOrBlank() && !email.isNullOrBlank() && !password.isNullOrBlank()) {
                val url = serverUrl(server)
                if (url != null) {
                    try {
                        val (token, user) = Api(url, null).login(email.trim(), password, Api.device(Build.MODEL))
                        completeSignIn(url, token, user, skipNotificationsStep = true)
                    } catch (e: ApiException) {
                        say("Test sign-in failed: ${e.message}")
                        return@launch
                    }
                }
            }

            if (notifyRunId > 0L) {
                val api = store.api()
                if (api != null) {
                    try {
                        val r = api.run(notifyRunId)
                        val plan = notifyPlanFor(r, NotifyPrefs(onFinished = true, onFailed = true))
                            ?: RunNotifyPlan(
                                runId = r.id,
                                channel = if (r.status == "failed") CH_FAILED else CH_FINISHED,
                                title = "#${r.number} ${r.notifSubject} ${r.status}" +
                                    (r.runtime?.name?.let { " on $it" } ?: ""),
                                text = r.error ?: headlineMetrics(r.summary, 2).joinToString(" · ") { "${it.first} ${formatMetric(it.second)}" }.ifEmpty { r.displayTitle },
                                canRerun = r.notebook != null,
                            )
                        Notify.postRun(getApplication(), plan)
                    } catch (_: Exception) {
                    }
                }
            }

            if (!open.isNullOrBlank() && store.signedIn) {
                when {
                    open == "runs" -> switchTab(Screen.Runs)
                    open.startsWith("run:") -> {
                        val id = open.removePrefix("run:").toLongOrNull()
                        if (id != null) {
                            goRoot(Screen.Runs)
                            openRun(id)
                        }
                    }
                    open == "notebooks" -> switchTab(Screen.Notebooks)
                    open.startsWith("notebook:") -> {
                        val id = open.removePrefix("notebook:").toLongOrNull()
                        if (id != null) {
                            goRoot(Screen.Notebooks)
                            openNotebook(id, openRunJob = false)
                        }
                    }
                    open.startsWith("runjob:") -> {
                        val id = open.removePrefix("runjob:").toLongOrNull()
                        if (id != null) {
                            goRoot(Screen.Notebooks)
                            openNotebook(id, openRunJob = true)
                        }
                    }
                    open == "runtimes" -> switchTab(Screen.Runtimes)
                    open == "models" -> switchTab(Screen.Models)
                    open.startsWith("model:") -> {
                        val ref = open.removePrefix("model:")
                        if (ref.isNotEmpty()) {
                            goRoot(Screen.Models)
                            openModel(ref)
                        }
                    }
                    open == "settings" -> {
                        goRoot(Screen.Runs)
                        open(Screen.Settings)
                    }
                }
            }
        }
    }
}
