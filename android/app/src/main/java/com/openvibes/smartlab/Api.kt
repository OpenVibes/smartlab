package com.openvibes.smartlab

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : IOException(message) {
    val signedOut get() = code == 401
}

/** Smart Lab JSON API (`/api/v1/...`), authenticated with Bearer session token. */
class Api(val base: String, private val token: String?) {

    private fun url(path: String) = base.trimEnd('/') + "/api/v1" + path

    private fun request(path: String, method: String, body: JSONObject?): Request {
        val b = Request.Builder().url(url(path)).header("Accept", "application/json")
        if (token != null) b.header("Authorization", "Bearer $token")
        val rb = when {
            body != null -> body.toString().toRequestBody(JSON)
            method == "GET" || method == "DELETE" -> null
            else -> ByteArray(0).toRequestBody(JSON)
        }
        return b.method(method, rb).build()
    }

    private suspend fun call(
        path: String,
        method: String = "GET",
        body: JSONObject? = null,
        client: OkHttpClient = http,
    ): JSONObject = withContext(Dispatchers.IO) {
        try {
            client.newCall(request(path, method, body)).execute().use { r ->
                val text = r.body?.string().orEmpty()
                if (!r.isSuccessful) {
                    val detail = try { JSONObject(text).opt("detail") } catch (_: Exception) { null }
                    val words = when (detail) {
                        is String -> detail
                        is JSONArray -> "The server refused that (${detail.optJSONObject(0)?.optString("msg") ?: "invalid"})"
                        else -> when (r.code) {
                            401 -> "Signed out. Sign in again."
                            404 -> "Not found on this server"
                            429 -> "Too many tries. Wait a few minutes."
                            else -> "The server answered ${r.code}"
                        }
                    }
                    throw ApiException(r.code, words)
                }
                if (text.isBlank()) JSONObject() else JSONObject(text)
            }
        } catch (e: ApiException) {
            throw e
        } catch (_: org.json.JSONException) {
            throw ApiException(0, "That address answered, but not like a Smart Lab server")
        } catch (_: IOException) {
            throw ApiException(0, "Can't reach the server. Is Tailscale on?")
        }
    }

    private fun q(v: Any) = URLEncoder.encode(v.toString(), "UTF-8")

    private fun encodePathSegments(path: String): String =
        path.split('/').joinToString("/") { URLEncoder.encode(it, "UTF-8").replace("+", "%20") }

    fun authHeader(): String? = token?.let { "Bearer $it" }

    // ---------------------------------------------------------------- auth

    suspend fun health() = Parse.health(call("/health", client = quick))
    suspend fun authState() = Parse.authState(call("/auth/state", client = quick))

    suspend fun login(email: String, password: String, device: String): Pair<String, User> {
        val o = call("/auth/login", "POST", JSONObject().put("email", email).put("password", password).put("device", device))
        return o.getString("token") to Parse.user(o.getJSONObject("user"))
    }

    suspend fun register(email: String, password: String, name: String): Pair<String, User> {
        val o = call("/auth/register", "POST", JSONObject().put("email", email).put("password", password).put("name", name))
        return o.getString("token") to Parse.user(o.getJSONObject("user"))
    }

    suspend fun logout() { call("/auth/logout", "POST") }
    suspend fun me() = Parse.user(call("/auth/me").getJSONObject("user"))

    // ---------------------------------------------------------------- projects & notebooks

    suspend fun projects() = Parse.projects(call("/projects"))

    suspend fun notebooks(project: String? = null): List<Notebook> {
        val p = if (!project.isNullOrBlank()) "/notebooks?project=${q(project)}" else "/notebooks"
        return Parse.notebooks(call(p))
    }

    suspend fun notebook(ref: String) = Parse.notebookDetail(call("/notebooks/${q(ref)}"))

    suspend fun startNotebookRun(
        notebookId: Long,
        runtimeId: Long,
        params: Map<String, Any>,
        options: Map<String, Any>,
        title: String = "",
    ): LabRun {
        val body = JSONObject()
            .put("runtime", runtimeId)
            .put("params", mapToJson(params))
            .put("options", mapToJson(options))
        if (title.isNotBlank()) body.put("title", title.trim())
        return Parse.run(call("/notebooks/$notebookId/runs", "POST", body, client = slow).getJSONObject("run"))
    }

    // ---------------------------------------------------------------- runs

    suspend fun runs(
        project: String? = null,
        notebook: String? = null,
        status: String = "",
        runtime: Long? = null,
        mode: String = "",
        query: String = "",
        limit: Int = 50,
        starred: Boolean = false,
    ): List<LabRun> {
        val p = StringBuilder("/runs?limit=$limit")
        if (!project.isNullOrBlank()) p.append("&project=").append(q(project))
        if (!notebook.isNullOrBlank()) p.append("&notebook=").append(q(notebook))
        if (status.isNotBlank()) p.append("&status=").append(q(status))
        if (runtime != null) p.append("&runtime=").append(runtime)
        if (mode.isNotBlank()) p.append("&mode=").append(q(mode))
        if (query.isNotBlank()) p.append("&q=").append(q(query.trim()))
        if (starred) p.append("&starred=true")
        return Parse.runs(call(p.toString()))
    }

    suspend fun run(id: Long) = Parse.run(call("/runs/$id").getJSONObject("run"))

    suspend fun runExecs(id: Long) = Parse.execs(call("/runs/$id/execs"))

    suspend fun runMetrics(id: Long, keys: List<String> = emptyList()): Map<String, List<MetricPoint>> {
        val p = if (keys.isEmpty()) "/runs/$id/metrics" else "/runs/$id/metrics?keys=${q(keys.joinToString(","))}"
        return Parse.metrics(call(p))
    }

    suspend fun patchRun(
        id: Long,
        notes: String? = null,
        tags: List<String>? = null,
        starred: Boolean? = null,
        title: String? = null,
    ): LabRun {
        val body = JSONObject()
        if (notes != null) body.put("notes", notes)
        if (tags != null) body.put("tags", JSONArray(tags))
        if (starred != null) body.put("starred", starred)
        if (title != null) body.put("title", title)
        return Parse.run(call("/runs/$id", "PATCH", body).getJSONObject("run"))
    }

    suspend fun cancelRun(id: Long) = Parse.run(call("/runs/$id/cancel", "POST").getJSONObject("run"))

    suspend fun rerun(
        id: Long,
        runtimeId: Long? = null,
        params: Map<String, Any>? = null,
    ): LabRun {
        val body = JSONObject()
        if (runtimeId != null) body.put("runtime", runtimeId)
        if (params != null) body.put("params", mapToJson(params))
        return Parse.run(call("/runs/$id/rerun", "POST", body, client = slow).getJSONObject("run"))
    }

    fun runFileUrl(runId: Long, path: String, download: Boolean = false): String {
        val suffix = if (download) "?download=1" else ""
        return url("/runs/$runId/files/${encodePathSegments(path)}$suffix")
    }

    suspend fun runFileBytes(runId: Long, path: String, maxBytes: Long = 16L shl 20): ByteArray = withContext(Dispatchers.IO) {
        val req = request("/runs/$runId/files/${encodePathSegments(path)}", "GET", null)
            .newBuilder().header("Accept", "*/*").build()
        try {
            http.newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, "Couldn't load file (${r.code})")
                val body = r.body ?: throw ApiException(0, "Empty file")
                if (body.contentLength() > maxBytes) throw ApiException(0, "File is too large to preview here")
                body.bytes()
            }
        } catch (e: ApiException) {
            throw e
        } catch (_: IOException) {
            throw ApiException(0, "Can't reach the server")
        }
    }

    suspend fun runLog(runId: Long): String = withContext(Dispatchers.IO) {
        val req = request("/runs/$runId/log", "GET", null).newBuilder().header("Accept", "text/plain").build()
        try {
            http.newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, "Couldn't load log (${r.code})")
                r.body?.string().orEmpty()
            }
        } catch (e: ApiException) {
            throw e
        } catch (_: IOException) {
            throw ApiException(0, "Can't reach the server")
        }
    }

    // ---------------------------------------------------------------- runtimes

    suspend fun runtimes() = Parse.runtimesResp(call("/runtimes"))

    // ---------------------------------------------------------------- models

    suspend fun models(project: String? = null): List<LabModel> {
        val p = if (!project.isNullOrBlank()) "/models?project=${q(project)}" else "/models"
        return Parse.models(call(p))
    }

    suspend fun model(ref: String) = Parse.model(call("/models/${q(ref)}").getJSONObject("model"))

    suspend fun patchModelVersion(versionId: Long, stage: String? = null, note: String? = null): ModelVersion {
        val body = JSONObject()
        if (stage != null) body.put("stage", stage)
        if (note != null) body.put("note", note)
        return Parse.modelVersion(call("/models/versions/$versionId", "PATCH", body).getJSONObject("version"))
    }

    fun modelVersionDownloadUrl(versionId: Long): String = url("/models/versions/$versionId/download")

    // ---------------------------------------------------------------- stream

    fun stream(): Call = streaming.newCall(
        request("/stream", "GET", null).newBuilder().header("Accept", "text/event-stream").build()
    )

    private fun mapToJson(map: Map<String, Any>): JSONObject {
        val o = JSONObject()
        for ((k, v) in map) {
            when (v) {
                is List<*> -> o.put(k, JSONArray(v))
                else -> o.put(k, v)
            }
        }
        return o
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()
        val http: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .build()
        private val quick = http.newBuilder().readTimeout(8, TimeUnit.SECONDS).build()
        private val slow = http.newBuilder().readTimeout(45, TimeUnit.SECONDS).build()
        /** Server pings every 15s; 45s of silence means the stream is gone. */
        private val streaming = http.newBuilder().readTimeout(45, TimeUnit.SECONDS).retryOnConnectionFailure(false).build()

        fun device(model: String) = "Android · ${model.ifBlank { "phone" }}"
    }
}
