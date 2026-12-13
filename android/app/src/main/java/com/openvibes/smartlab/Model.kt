package com.openvibes.smartlab

import org.json.JSONArray
import org.json.JSONObject

data class Health(val app: String, val version: String, val ok: Boolean)
data class AuthState(val needsOwner: Boolean, val registrationOpen: Boolean)
data class User(val id: Long, val email: String, val name: String, val role: String)

data class ProjectRef(val id: Long, val slug: String, val name: String)

data class Project(
    val id: Long,
    val slug: String,
    val name: String,
    val description: String,
    val notebooks: Int,
    val runs: Int,
    val models: Int,
    val folder: String,
    val createdAt: String,
    val updatedAt: String,
)

data class LastRun(
    val id: Long,
    val number: Int,
    val status: String,
    val provider: String,
    val runtime: String,
    val at: String,
)

data class Notebook(
    val id: Long,
    val slug: String,
    val name: String,
    val rev: Int,
    val project: ProjectRef,
    val runtimeId: Long?,
    val updatedAt: String,
    val updatedBy: String,
    val file: String,
    val lastRun: LastRun?,
)

sealed class NbOutput {
    data class Stream(val name: String, val text: String) : NbOutput()
    data class Display(val outputType: String, val data: Map<String, String>) : NbOutput()
    data class Error(val ename: String, val evalue: String, val traceback: List<String>) : NbOutput()
}

data class NbCell(
    val id: String,
    val cellType: String,
    val source: String,
    val tags: List<String>,
    val outputs: List<NbOutput>,
    val executionCount: Int?,
)

data class NbDoc(val cells: List<NbCell>)

data class NotebookDetail(
    val notebook: Notebook,
    val doc: NbDoc,
)

data class GpuInfo(val name: String, val memMb: Int)

data class RuntimeInfo(
    val hostname: String = "",
    val platform: String = "",
    val python: String = "",
    val gpus: List<GpuInfo> = emptyList(),
    val cpu: Int = 0,
    val ramGb: Double = 0.0,
    val packages: Map<String, String> = emptyMap(),
    val cuda: String = "",
)

data class RuntimeStats(
    val gpuUtil: Double? = null,
    val gpuMemUsed: Double? = null,
    val gpuMemTotal: Double? = null,
    val gpuTemp: Double? = null,
    val cpu: Double? = null,
    val ramUsed: Double? = null,
    val ramTotal: Double? = null,
    val load: Double? = null,
    val diskFree: Double? = null,
) {
    val hasAny: Boolean
        get() = gpuUtil != null || gpuMemTotal != null || cpu != null || ramTotal != null
}

data class Runtime(
    val id: Long,
    val slug: String,
    val name: String,
    val kind: String,
    val state: String,
    val online: Boolean,
    val interactive: Boolean,
    val enabled: Boolean,
    val error: String,
    val config: Map<String, String>,
    val configAccelerator: String,
    val configDatasets: List<String>,
    val configInternet: Boolean,
    val info: RuntimeInfo,
    val stats: RuntimeStats,
    val lastSeen: String?,
    val sessions: Int,
    val activeRuns: Int,
) {
    /** Why this runtime cannot be chosen right now, or null if runnable. */
    val offlineReason: String?
        get() = when {
            !enabled -> "Disabled"
            online -> null
            error.isNotBlank() -> error
            state == "needs key" -> "Needs API key in web app"
            state == "waiting" -> "Waiting for Colab cell to connect"
            state == "connecting" -> "Connecting…"
            state == "failed" -> "Connection failed"
            else -> "Offline"
        }
}

data class RuntimesResp(
    val runtimes: List<Runtime>,
    val accelerators: List<String>,
    val server: String,
)

data class NotebookRef(val id: Long, val name: String, val rev: Int)
data class RuntimeRef(val id: Long, val name: String, val kind: String)
data class RunProgress(val cell: Int, val cells: Int)
data class RunExternal(val kernel: String, val url: String, val version: String)

data class Artifact(
    val id: Long,
    val path: String,
    val size: Long,
    val mime: String,
    val updatedAt: String,
    val modelVersionId: Long?,
    val file: String,
) {
    val name: String get() = path.substringAfterLast('/')
    val isImage: Boolean
        get() = mime.startsWith("image/", ignoreCase = true) ||
            path.substringAfterLast('.', "").lowercase() in setOf("png", "jpg", "jpeg", "gif", "webp")
    val isText: Boolean
        get() = mime.startsWith("text/", ignoreCase = true) ||
            mime == "application/json" ||
            mime == "application/x-yaml" ||
            path.substringAfterLast('.', "").lowercase() in setOf("txt", "csv", "tsv", "json", "md", "log", "yaml", "yml", "py")
}

data class RunModelRef(val name: String, val version: Int, val id: Long, val modelId: Long)

data class LabRun(
    val id: Long,
    val number: Int,
    val title: String,
    val project: ProjectRef,
    val notebook: NotebookRef?,
    val runtime: RuntimeRef?,
    val mode: String,
    val status: String,
    val error: String?,
    val params: Map<String, String>,
    val options: Map<String, String>,
    val summary: Map<String, Double>,
    val progress: RunProgress?,
    val external: RunExternal?,
    val notes: String,
    val tags: List<String>,
    val starred: Boolean,
    val createdBy: String,
    val createdAt: String,
    val startedAt: String?,
    val finishedAt: String?,
    val durationS: Double?,
    val folder: String,
    val artifacts: List<Artifact> = emptyList(),
    val metricKeys: List<String> = emptyList(),
    val loggedParams: Map<String, String> = emptyMap(),
    val models: List<RunModelRef> = emptyList(),
) {
    val isActive: Boolean get() = status == "queued" || status == "starting" || status == "running"
    val isRunning: Boolean get() = status == "running"
    val isTerminalBatch: Boolean get() = mode == "batch" && status in TERMINAL_BATCH_STATUSES
    val displayTitle: String
        get() = title.ifBlank { notebook?.name ?: "Run #$number" }
    val notifSubject: String
        get() = notebook?.name?.ifBlank { null } ?: title.ifBlank { "Run" }

    companion object {
        val TERMINAL_BATCH_STATUSES = setOf("succeeded", "failed", "cancelled")
    }
}

data class CellExec(
    val id: String,
    val cellId: String,
    val index: Int,
    val code: String,
    val outputs: List<NbOutput>,
    val status: String,
    val count: Int?,
    val startedAt: String?,
    val finishedAt: String?,
    val seconds: Double?,
)

data class MetricPoint(val step: Double, val value: Double)
data class MetricRow(val key: String, val step: Double, val value: Double)

data class ModelFile(val path: String, val size: Long)
data class ModelRunRef(val number: Int, val runtime: String, val kind: String)

data class ModelVersion(
    val id: Long,
    val version: Int,
    val runId: Long?,
    val run: ModelRunRef?,
    val size: Long,
    val files: List<ModelFile>,
    val metrics: Map<String, Double>,
    val framework: String,
    val note: String,
    val stage: String,
    val createdAt: String,
    val folder: String,
)

data class LabModel(
    val id: Long,
    val name: String,
    val description: String,
    val project: ProjectRef?,
    val versions: Int,
    val size: Long,
    val updatedAt: String,
    val latest: ModelVersion?,
    val allVersions: List<ModelVersion> = emptyList(),
)

sealed class StreamEvent {
    data class RunUpdated(val run: LabRun) : StreamEvent()
    data class ExecUpdated(val exec: CellExec) : StreamEvent()
    data class OutputUpdated(
        val execId: String,
        val cellId: String,
        val notebookId: Long,
        val runId: Long,
        val outputs: List<NbOutput>,
        val total: Int,
    ) : StreamEvent()
    data class MetricsAdded(val runId: Long, val rows: List<MetricRow>) : StreamEvent()
    data class StatsUpdated(val runtimeId: Long, val stats: RuntimeStats) : StreamEvent()
    data object RuntimesChanged : StreamEvent()
    data class NotebooksChanged(val project: String) : StreamEvent()
    data object ProjectsChanged : StreamEvent()
    data object ModelsChanged : StreamEvent()
    data class ArtifactAdded(val runId: Long, val path: String) : StreamEvent()
    data class RunDeleted(val id: Long) : StreamEvent()
    data class ExecsChanged(val runId: Long) : StreamEvent()
    data class Other(val type: String) : StreamEvent()
}

object Parse {
    private fun JSONObject.str(k: String): String =
        if (isNull(k)) "" else optString(k, "")

    private fun JSONObject.strOrNull(k: String): String? =
        if (isNull(k)) null else optString(k, "").takeIf { it.isNotEmpty() }

    private fun JSONObject.longOrNull(k: String): Long? =
        if (isNull(k) || !has(k)) null else optLong(k)

    private fun JSONObject.intOrNull(k: String): Int? =
        if (isNull(k) || !has(k)) null else optInt(k)

    private fun JSONObject.dblOrNull(k: String): Double? {
        if (isNull(k) || !has(k)) return null
        val v = optDouble(k, Double.NaN)
        return if (v.isNaN() || v.isInfinite()) null else v
    }

    private fun strings(a: JSONArray?): List<String> {
        if (a == null) return emptyList()
        return (0 until a.length()).mapNotNull { i ->
            if (a.isNull(i)) null else a.optString(i)
        }
    }

    private fun stringOrLines(v: Any?): String = when (v) {
        null, JSONObject.NULL -> ""
        is String -> v
        is JSONArray -> buildString {
            for (i in 0 until v.length()) append(v.optString(i, ""))
        }
        else -> v.toString()
    }

    private fun stringMap(o: JSONObject?): Map<String, String> {
        if (o == null) return emptyMap()
        val out = LinkedHashMap<String, String>()
        val keys = o.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            if (o.isNull(k)) continue
            val v = o.opt(k)
            out[k] = when (v) {
                is JSONArray -> (0 until v.length()).joinToString(", ") { v.opt(it)?.toString().orEmpty() }
                else -> v?.toString().orEmpty()
            }
        }
        return out
    }

    private fun doubleMap(o: JSONObject?): Map<String, Double> {
        if (o == null) return emptyMap()
        val out = LinkedHashMap<String, Double>()
        val keys = o.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            val v = o.optDouble(k, Double.NaN)
            if (!v.isNaN() && !v.isInfinite()) out[k] = v
        }
        return out
    }

    fun health(o: JSONObject) = Health(o.str("app"), o.str("version"), o.optBoolean("ok"))

    fun authState(o: JSONObject) = AuthState(
        needsOwner = o.optBoolean("needs_owner"),
        registrationOpen = o.optBoolean("registration_open"),
    )

    fun user(o: JSONObject) = User(
        id = o.optLong("id"),
        email = o.str("email"),
        name = o.str("name"),
        role = o.str("role"),
    )

    fun projectRef(o: JSONObject?): ProjectRef =
        if (o == null) ProjectRef(0, "", "")
        else ProjectRef(o.optLong("id"), o.str("slug"), o.str("name"))

    fun project(o: JSONObject) = Project(
        id = o.optLong("id"),
        slug = o.str("slug"),
        name = o.str("name"),
        description = o.str("description"),
        notebooks = o.optInt("notebooks"),
        runs = o.optInt("runs"),
        models = o.optInt("models"),
        folder = o.str("folder"),
        createdAt = o.str("created_at"),
        updatedAt = o.str("updated_at"),
    )

    fun projects(o: JSONObject): List<Project> {
        val a = o.optJSONArray("projects") ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::project) }
    }

    fun lastRun(o: JSONObject?): LastRun? {
        if (o == null) return null
        return LastRun(
            id = o.optLong("id"),
            number = o.optInt("number"),
            status = o.str("status"),
            provider = o.str("provider"),
            runtime = o.str("runtime"),
            at = o.str("at"),
        )
    }

    fun notebook(o: JSONObject) = Notebook(
        id = o.optLong("id"),
        slug = o.str("slug"),
        name = o.str("name"),
        rev = o.optInt("rev"),
        project = projectRef(o.optJSONObject("project")),
        runtimeId = o.longOrNull("runtime_id"),
        updatedAt = o.str("updated_at"),
        updatedBy = o.str("updated_by"),
        file = o.str("file"),
        lastRun = lastRun(o.optJSONObject("last_run")),
    )

    fun notebooks(o: JSONObject): List<Notebook> {
        val a = o.optJSONArray("notebooks") ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::notebook) }
    }

    fun output(o: JSONObject): NbOutput? {
        return when (val type = o.str("output_type")) {
            "stream" -> NbOutput.Stream(
                name = o.str("name").ifEmpty { "stdout" },
                text = stringOrLines(o.opt("text")),
            )
            "display_data", "execute_result" -> {
                val dataObj = o.optJSONObject("data")
                val map = LinkedHashMap<String, String>()
                if (dataObj != null) {
                    val keys = dataObj.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        if (!dataObj.isNull(k)) map[k] = stringOrLines(dataObj.opt(k))
                    }
                }
                NbOutput.Display(type, map)
            }
            "error" -> NbOutput.Error(
                ename = o.str("ename"),
                evalue = o.str("evalue"),
                traceback = strings(o.optJSONArray("traceback")),
            )
            else -> null
        }
    }

    fun outputs(a: JSONArray?): List<NbOutput> {
        if (a == null) return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::output) }
    }

    fun cell(o: JSONObject): NbCell {
        val meta = o.optJSONObject("metadata")
        return NbCell(
            id = o.str("id"),
            cellType = o.str("cell_type").ifEmpty { "code" },
            source = stringOrLines(o.opt("source")),
            tags = strings(meta?.optJSONArray("tags")),
            outputs = outputs(o.optJSONArray("outputs")),
            executionCount = o.intOrNull("execution_count"),
        )
    }

    fun doc(o: JSONObject?): NbDoc {
        val a = o?.optJSONArray("cells") ?: return NbDoc(emptyList())
        return NbDoc((0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::cell) })
    }

    fun notebookDetail(o: JSONObject) = NotebookDetail(
        notebook = notebook(o.getJSONObject("notebook")),
        doc = doc(o.optJSONObject("doc")),
    )

    fun runtimeInfo(o: JSONObject?): RuntimeInfo {
        if (o == null) return RuntimeInfo()
        val gpuArr = o.optJSONArray("gpus")
        val gpus = if (gpuArr == null) emptyList() else (0 until gpuArr.length()).mapNotNull {
            val g = gpuArr.optJSONObject(it) ?: return@mapNotNull null
            GpuInfo(g.str("name"), g.optInt("mem_mb"))
        }
        return RuntimeInfo(
            hostname = o.str("hostname"),
            platform = o.str("platform"),
            python = o.str("python"),
            gpus = gpus,
            cpu = o.optInt("cpu"),
            ramGb = o.dblOrNull("ram_gb") ?: 0.0,
            packages = stringMap(o.optJSONObject("packages")),
            cuda = o.str("cuda"),
        )
    }

    fun runtimeStats(o: JSONObject?): RuntimeStats {
        if (o == null) return RuntimeStats()
        return RuntimeStats(
            gpuUtil = o.dblOrNull("gpu_util"),
            gpuMemUsed = o.dblOrNull("gpu_mem_used"),
            gpuMemTotal = o.dblOrNull("gpu_mem_total"),
            gpuTemp = o.dblOrNull("gpu_temp"),
            cpu = o.dblOrNull("cpu"),
            ramUsed = o.dblOrNull("ram_used"),
            ramTotal = o.dblOrNull("ram_total"),
            load = o.dblOrNull("load"),
            diskFree = o.dblOrNull("disk_free"),
        )
    }

    fun runtime(o: JSONObject): Runtime {
        val cfg = o.optJSONObject("config")
        val datasets = strings(cfg?.optJSONArray("datasets"))
        return Runtime(
            id = o.optLong("id"),
            slug = o.str("slug"),
            name = o.str("name"),
            kind = o.str("kind"),
            state = o.str("state"),
            online = o.optBoolean("online"),
            interactive = o.optBoolean("interactive"),
            enabled = o.optBoolean("enabled", true),
            error = o.str("error"),
            config = stringMap(cfg),
            configAccelerator = cfg?.str("accelerator") ?: "gpu-t4",
            configDatasets = datasets,
            configInternet = cfg?.optBoolean("internet", true) ?: true,
            info = runtimeInfo(o.optJSONObject("info")),
            stats = runtimeStats(o.optJSONObject("stats")),
            lastSeen = o.strOrNull("last_seen"),
            sessions = o.optInt("sessions"),
            activeRuns = o.optInt("active_runs"),
        )
    }

    fun runtimesResp(o: JSONObject): RuntimesResp {
        val a = o.optJSONArray("runtimes")
        val list = if (a == null) emptyList() else (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::runtime) }
        val accels = strings(o.optJSONArray("accelerators")).ifEmpty { listOf("cpu", "gpu-t4", "tpu-v5e") }
        return RuntimesResp(list, accels, o.str("server"))
    }

    fun artifact(o: JSONObject) = Artifact(
        id = o.optLong("id"),
        path = o.str("path"),
        size = o.optLong("size"),
        mime = o.str("mime"),
        updatedAt = o.str("updated_at"),
        modelVersionId = o.longOrNull("model_version_id"),
        file = o.str("file"),
    )

    fun run(o: JSONObject): LabRun {
        val nbObj = o.optJSONObject("notebook")
        val rtObj = o.optJSONObject("runtime")
        val progObj = o.optJSONObject("progress")
        val extObj = o.optJSONObject("external")
        val artArr = o.optJSONArray("artifacts")
        val modArr = o.optJSONArray("models")
        return LabRun(
            id = o.optLong("id"),
            number = o.optInt("number"),
            title = o.str("title"),
            project = projectRef(o.optJSONObject("project")),
            notebook = nbObj?.let { NotebookRef(it.optLong("id"), it.str("name"), it.optInt("rev")) },
            runtime = rtObj?.let { RuntimeRef(it.optLong("id"), it.str("name"), it.str("kind")) },
            mode = o.str("mode").ifEmpty { "batch" },
            status = o.str("status"),
            error = o.strOrNull("error"),
            params = stringMap(o.optJSONObject("params")),
            options = stringMap(o.optJSONObject("options")),
            summary = doubleMap(o.optJSONObject("summary")),
            progress = progObj?.let { RunProgress(it.optInt("cell"), it.optInt("cells")) },
            external = extObj?.let { RunExternal(it.str("kernel"), it.str("url"), it.str("version")) },
            notes = o.str("notes"),
            tags = strings(o.optJSONArray("tags")),
            starred = o.optBoolean("starred"),
            createdBy = o.str("created_by"),
            createdAt = o.str("created_at"),
            startedAt = o.strOrNull("started_at"),
            finishedAt = o.strOrNull("finished_at"),
            durationS = o.dblOrNull("duration_s"),
            folder = o.str("folder"),
            artifacts = if (artArr == null) emptyList() else (0 until artArr.length()).mapNotNull { artArr.optJSONObject(it)?.let(::artifact) },
            metricKeys = strings(o.optJSONArray("metric_keys")),
            loggedParams = stringMap(o.optJSONObject("logged_params")),
            models = if (modArr == null) emptyList() else (0 until modArr.length()).mapNotNull {
                val m = modArr.optJSONObject(it) ?: return@mapNotNull null
                RunModelRef(m.str("name"), m.optInt("version"), m.optLong("id"), m.optLong("model_id"))
            },
        )
    }

    fun runs(o: JSONObject): List<LabRun> {
        val a = o.optJSONArray("runs") ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::run) }
    }

    fun exec(o: JSONObject) = CellExec(
        id = o.str("id"),
        cellId = o.str("cell_id"),
        index = o.optInt("index"),
        code = o.str("code"),
        outputs = outputs(o.optJSONArray("outputs")),
        status = o.str("status"),
        count = o.intOrNull("count"),
        startedAt = o.strOrNull("started_at"),
        finishedAt = o.strOrNull("finished_at"),
        seconds = o.dblOrNull("seconds"),
    )

    fun execs(o: JSONObject): List<CellExec> {
        val a = o.optJSONArray("execs") ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::exec) }
    }

    fun metrics(o: JSONObject): Map<String, List<MetricPoint>> {
        val m = o.optJSONObject("metrics") ?: return emptyMap()
        val out = LinkedHashMap<String, List<MetricPoint>>()
        val keys = m.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            val arr = m.optJSONArray(k) ?: continue
            val pts = ArrayList<MetricPoint>(arr.length())
            for (i in 0 until arr.length()) {
                val pair = arr.optJSONArray(i) ?: continue
                if (pair.length() < 2) continue
                val step = pair.optDouble(0, Double.NaN)
                val value = pair.optDouble(1, Double.NaN)
                if (!step.isNaN() && !value.isNaN() && !step.isInfinite() && !value.isInfinite()) {
                    pts += MetricPoint(step, value)
                }
            }
            out[k] = pts
        }
        return out
    }

    fun modelVersion(o: JSONObject): ModelVersion {
        val runObj = o.optJSONObject("run")
        val filesArr = o.optJSONArray("files")
        val files = if (filesArr == null) emptyList() else (0 until filesArr.length()).mapNotNull {
            val f = filesArr.optJSONObject(it) ?: return@mapNotNull null
            ModelFile(f.str("path"), f.optLong("size"))
        }
        return ModelVersion(
            id = o.optLong("id"),
            version = o.optInt("version"),
            runId = o.longOrNull("run_id"),
            run = runObj?.let { ModelRunRef(it.optInt("number"), it.str("runtime"), it.str("kind")) },
            size = o.optLong("size"),
            files = files,
            metrics = doubleMap(o.optJSONObject("metrics")),
            framework = o.str("framework"),
            note = o.str("note"),
            stage = o.str("stage"),
            createdAt = o.str("created_at"),
            folder = o.str("folder"),
        )
    }

    fun model(o: JSONObject): LabModel {
        val proj = o.optJSONObject("project")?.let(::projectRef)
            ?: o.strOrNull("project")?.let { ProjectRef(0, it, it) }
        val latest = o.optJSONObject("latest")?.let(::modelVersion)
        val allArr = o.optJSONArray("all_versions")
        val all = if (allArr == null) emptyList() else (0 until allArr.length()).mapNotNull {
            allArr.optJSONObject(it)?.let(::modelVersion)
        }
        return LabModel(
            id = o.optLong("id"),
            name = o.str("name"),
            description = o.str("description"),
            project = proj,
            versions = o.optInt("versions"),
            size = o.optLong("size"),
            updatedAt = o.str("updated_at"),
            latest = latest,
            allVersions = all,
        )
    }

    fun models(o: JSONObject): List<LabModel> {
        val a = o.optJSONArray("models") ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.let(::model) }
    }

    fun streamEvent(data: String): StreamEvent? {
        val o = try { JSONObject(data) } catch (_: Exception) { return null }
        return when (val type = o.str("type")) {
            "run" -> o.optJSONObject("run")?.let { StreamEvent.RunUpdated(run(it)) }
            "exec" -> o.optJSONObject("exec")?.let { StreamEvent.ExecUpdated(exec(it)) }
            "output" -> StreamEvent.OutputUpdated(
                execId = o.str("exec"),
                cellId = o.str("cell_id"),
                notebookId = o.optLong("notebook_id"),
                runId = o.optLong("run"),
                outputs = outputs(o.optJSONArray("outputs")),
                total = o.optInt("total"),
            )
            "metrics" -> {
                val arr = o.optJSONArray("rows")
                val rows = if (arr == null) emptyList() else (0 until arr.length()).mapNotNull {
                    val r = arr.optJSONObject(it) ?: return@mapNotNull null
                    val step = r.optDouble("step", Double.NaN)
                    val value = r.optDouble("value", Double.NaN)
                    val key = r.str("key")
                    if (key.isEmpty() || step.isNaN() || value.isNaN()) null else MetricRow(key, step, value)
                }
                StreamEvent.MetricsAdded(o.optLong("run"), rows)
            }
            "stats" -> StreamEvent.StatsUpdated(o.optLong("runtime"), runtimeStats(o.optJSONObject("stats")))
            "runtimes" -> StreamEvent.RuntimesChanged
            "notebooks" -> StreamEvent.NotebooksChanged(o.str("project"))
            "projects" -> StreamEvent.ProjectsChanged
            "models" -> StreamEvent.ModelsChanged
            "artifact" -> StreamEvent.ArtifactAdded(o.optLong("run"), o.str("path"))
            "run_deleted" -> StreamEvent.RunDeleted(o.optLong("id"))
            "execs" -> StreamEvent.ExecsChanged(o.optLong("run"))
            else -> StreamEvent.Other(type)
        }
    }
}
