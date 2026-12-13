package com.openvibes.smartlab

import org.json.JSONArray
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow

/** Plain logic with no Android dependencies so JVM unit tests run cleanly. */

// ------------------------------------------------------------------ server address

/**
 * What the user typed -> a base URL ending in "/", or null when it can't be a Smart Lab server.
 * "100.64.0.1:8900" -> "http://100.64.0.1:8900/". No user info, path, query or other schemes.
 */
fun serverUrl(typed: String): String? {
    var s = typed.trim()
    if (s.isEmpty()) return null
    if (!s.contains("://")) s = "http://$s"
    val scheme = s.substringBefore("://").lowercase()
    if (scheme != "http" && scheme != "https") return null
    val rest = s.substringAfter("://").trimEnd('/')
    if (rest.isEmpty() || rest.any { it == '@' || it == '/' || it == '?' || it == '#' || it.isWhitespace() }) return null
    val host = if (rest.startsWith("[")) rest.substringBefore("]") + "]" else rest.substringBeforeLast(':', rest)
    val port = if (rest.startsWith("[")) rest.substringAfter("]").removePrefix(":") else if (':' in rest) rest.substringAfterLast(':') else ""
    if (host.isEmpty() || host == "[]") return null
    if (!host.startsWith("[") && !host.all { it.isLetterOrDigit() || it == '.' || it == '-' }) return null
    if (port.isNotEmpty() && (port.toIntOrNull() ?: 0) !in 1..65535) return null
    return "$scheme://$rest/"
}

// ------------------------------------------------------------------ notification decision & run tracker

const val CH_FINISHED = "run_finished"
const val CH_FAILED = "run_failed"
const val CH_LIVE = "live"

data class NotifyPrefs(
    val onFinished: Boolean = true,
    val onFailed: Boolean = true,
)

data class RunNotifyPlan(
    val runId: Long,
    val channel: String,
    val title: String,
    val text: String,
    val canRerun: Boolean,
)

/**
 * Builds the notification plan for a batch run that reached a terminal state, or null when it should not notify.
 * Interactive sessions ending ("ended") never notify.
 */
fun notifyPlanFor(run: LabRun, prefs: NotifyPrefs = NotifyPrefs()): RunNotifyPlan? {
    if (run.mode != "batch") return null
    val (channel, verb, allowed) = when (run.status) {
        "succeeded" -> Triple(CH_FINISHED, "finished", prefs.onFinished)
        "failed" -> Triple(CH_FAILED, "failed", prefs.onFailed)
        "cancelled" -> Triple(CH_FINISHED, "cancelled", prefs.onFinished)
        else -> return null
    }
    if (!allowed) return null

    val runtimePart = run.runtime?.name?.takeIf { it.isNotBlank() }?.let { " on $it" } ?: ""
    val title = "#${run.number} ${run.notifSubject} $verb$runtimePart"

    val parts = ArrayList<String>()
    run.durationS?.let { parts += formatDuration(it) }
    if (run.status == "failed" && !run.error.isNullOrBlank()) {
        val firstLine = stripAnsi(run.error).lineSequence().map { it.trim() }.firstOrNull { it.isNotEmpty() } ?: ""
        if (firstLine.isNotEmpty()) parts += firstLine
    } else {
        for ((k, v) in headlineMetrics(run.summary, 2)) {
            parts += "$k ${formatMetric(v)}"
        }
    }
    val text = if (parts.isNotEmpty()) parts.joinToString(" · ") else run.displayTitle
    return RunNotifyPlan(
        runId = run.id,
        channel = channel,
        title = title,
        text = text,
        canRerun = run.notebook != null,
    )
}

/**
 * Remembers the last seen status per run id.
 * The first poll only seeds statuses (no notifications). Afterward, notifying only when a batch run
 * transitions into succeeded / failed / cancelled (and never re-notifying a run already recorded in that state).
 */
class RunStatusTracker(
    var seeded: Boolean = false,
    statuses: Map<Long, String> = emptyMap(),
) {
    private val statuses = LinkedHashMap(statuses)

    val size: Int get() = statuses.size

    fun statusOf(runId: Long): String? = statuses[runId]

    /** Processes a batch of runs from `GET /api/v1/runs?limit=30` and returns plans for runs that just finished/failed. */
    fun observeBatch(runs: List<LabRun>, prefs: NotifyPrefs = NotifyPrefs()): List<RunNotifyPlan> {
        if (!seeded) {
            seeded = true
            for (r in runs) record(r.id, r.status)
            return emptyList()
        }
        val plans = ArrayList<RunNotifyPlan>()
        for (r in runs) {
            observeOne(r, prefs)?.let { plans += it }
        }
        return plans
    }

    /** Processes a single run update (from SSE `run` event or poll). */
    fun observeOne(run: LabRun, prefs: NotifyPrefs = NotifyPrefs()): RunNotifyPlan? {
        val prev = statuses[run.id]
        record(run.id, run.status)
        if (!seeded) return null
        if (prev == run.status) return null
        // Already previously terminal -> never double-notify.
        if (prev in LabRun.TERMINAL_BATCH_STATUSES) return null
        return notifyPlanFor(run, prefs)
    }

    private fun record(id: Long, status: String) {
        statuses.remove(id)
        statuses[id] = status
        while (statuses.size > LIMIT) statuses.remove(statuses.keys.first())
    }

    fun toJson(): String = JSONObject()
        .put("seeded", seeded)
        .put("statuses", JSONObject().apply { statuses.forEach { (k, v) -> put(k.toString(), v) } })
        .toString()

    companion object {
        const val LIMIT = 500

        fun fromJson(raw: String?): RunStatusTracker {
            if (raw.isNullOrBlank()) return RunStatusTracker()
            return try {
                val o = JSONObject(raw)
                val s = o.optJSONObject("statuses") ?: JSONObject()
                val map = LinkedHashMap<Long, String>()
                val keys = s.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val id = k.toLongOrNull() ?: continue
                    val v = s.optString(k, "")
                    if (v.isNotEmpty()) map[id] = v
                }
                RunStatusTracker(o.optBoolean("seeded", false), map)
            } catch (_: Exception) {
                RunStatusTracker()
            }
        }
    }
}

// ------------------------------------------------------------------ headline metrics & formatting

private val HEADLINE_PRIORITY = listOf(
    "val_acc", "accuracy", "acc", "val_f1", "f1", "auc", "roc_auc",
    "val_loss", "loss", "train_loss", "rmse", "mae", "bleu", "perplexity",
)

fun headlineMetrics(summary: Map<String, Double>, max: Int = 2): List<Pair<String, Double>> {
    if (summary.isEmpty() || max <= 0) return emptyList()
    val out = ArrayList<Pair<String, Double>>(max)
    val used = HashSet<String>()
    for (k in HEADLINE_PRIORITY) {
        val v = summary[k] ?: continue
        out += k to v
        used += k
        if (out.size == max) return out
    }
    for ((k, v) in summary) {
        if (k in used) continue
        out += k to v
        if (out.size == max) return out
    }
    return out
}

fun formatMetric(v: Double): String {
    if (v.isNaN() || v.isInfinite()) return "—"
    val a = abs(v)
    return when {
        a == 0.0 -> "0"
        a < 1e-3 || a >= 1e5 -> String.format(Locale.ENGLISH, "%.2e", v)
        a < 10.0 -> String.format(Locale.ENGLISH, "%.3f", v).trimEnd('0').trimEnd('.')
        a < 1000.0 -> String.format(Locale.ENGLISH, "%.2f", v).trimEnd('0').trimEnd('.')
        else -> String.format(Locale.ENGLISH, "%.1f", v).trimEnd('0').trimEnd('.')
    }
}

fun formatDuration(seconds: Double?): String {
    if (seconds == null || seconds.isNaN() || seconds < 0) return ""
    val s = seconds.toLong()
    return when {
        seconds < 1.0 -> String.format(Locale.ENGLISH, "%.1fs", seconds)
        s < 60 -> "${s}s"
        s < 3600 -> "${s / 60}m ${s % 60}s"
        else -> "${s / 3600}h ${(s % 3600) / 60}m"
    }
}

fun formatSize(bytes: Long): String = when {
    bytes < 1024 -> "$bytes B"
    bytes < 1024 * 1024 -> "${(bytes + 512) / 1024} KB"
    bytes < 1024L * 1024L * 1024L -> String.format(Locale.ENGLISH, "%.1f MB", bytes / 1048576.0)
    else -> String.format(Locale.ENGLISH, "%.2f GB", bytes / 1073741824.0)
}

// ------------------------------------------------------------------ parameters cell parser

data class ParamEntry(val name: String, val value: String)

private val PARAM_IDENT = Regex("^[A-Za-z_][A-Za-z0-9_]*$")

/**
 * Parses simple `name = literal` assignments from a Jupyter cell tagged `parameters`.
 * Ignores blank lines, comments, imports, and complex expressions.
 */
fun parseParametersCell(source: String): List<ParamEntry> {
    val out = ArrayList<ParamEntry>()
    val seen = HashMap<String, Int>()
    for (rawLine in source.replace("\r\n", "\n").replace('\r', '\n').split('\n')) {
        val line = rawLine.trim()
        if (line.isEmpty() || line.startsWith("#")) continue
        val eq = findTopLevelAssign(line)
        if (eq <= 0) continue
        val lhs = line.substring(0, eq).trim()
        // Allow optional type annotation like `lr: float = 1e-3`
        val name = lhs.substringBefore(':').trim()
        if (!PARAM_IDENT.matches(name)) continue
        val rhs = stripInlineComment(line.substring(eq + 1)).trim()
        if (rhs.isEmpty() || !isSimpleLiteral(rhs)) continue
        val display = unquoteLiteral(rhs)
        val idx = seen[name]
        if (idx != null) {
            out[idx] = ParamEntry(name, display)
        } else {
            seen[name] = out.size
            out += ParamEntry(name, display)
        }
    }
    return out
}

/** Finds index of single `=` not part of `==`, `!=`, `<=`, `>=`, `+=`, etc., and not inside quotes/brackets. */
private fun findTopLevelAssign(line: String): Int {
    var quote = '\u0000'
    var depth = 0
    var i = 0
    while (i < line.length) {
        val c = line[i]
        if (quote != '\u0000') {
            if (c == '\\') { i += 2; continue }
            if (c == quote) quote = '\u0000'
        } else {
            when (c) {
                '\'', '"' -> quote = c
                '(', '[', '{' -> depth++
                ')', ']', '}' -> depth--
                '#' -> return -1
                '=' -> if (depth == 0) {
                    val prev = if (i > 0) line[i - 1] else ' '
                    val next = if (i + 1 < line.length) line[i + 1] else ' '
                    if (prev !in "!<>+-*/%&|^~:" && next != '=') return i
                }
            }
        }
        i++
    }
    return -1
}

private fun stripInlineComment(s: String): String {
    var quote = '\u0000'
    var i = 0
    while (i < s.length) {
        val c = s[i]
        if (quote != '\u0000') {
            if (c == '\\') { i += 2; continue }
            if (c == quote) quote = '\u0000'
        } else {
            when (c) {
                '\'', '"' -> quote = c
                '#' -> return s.substring(0, i)
            }
        }
        i++
    }
    return s
}

private fun isSimpleLiteral(rhs: String): Boolean {
    if (rhs == "True" || rhs == "False" || rhs == "None") return true
    if ((rhs.startsWith("\"") && rhs.endsWith("\"") && rhs.length >= 2) ||
        (rhs.startsWith("'") && rhs.endsWith("'") && rhs.length >= 2)) {
        return true
    }
    val num = rhs.replace("_", "")
    if (num.toLongOrNull() != null || num.toDoubleOrNull() != null) return true
    if ((rhs.startsWith("[") && rhs.endsWith("]")) || (rhs.startsWith("(") && rhs.endsWith(")"))) {
        return true
    }
    return false
}

private fun unquoteLiteral(rhs: String): String {
    if (rhs.length >= 2 && ((rhs.startsWith("\"") && rhs.endsWith("\"")) || (rhs.startsWith("'") && rhs.endsWith("'")))) {
        return rhs.substring(1, rhs.length - 1)
    }
    return rhs
}

/** Converts user-edited parameter text back into a typed JSON value (Long, Double, Boolean, null, JSONArray, or String). */
fun parseParamJsonValue(raw: String): Any {
    val s = raw.trim()
    if (s.equals("true", ignoreCase = true)) return true
    if (s.equals("false", ignoreCase = true)) return false
    if (s == "None" || s == "null") return JSONObject.NULL
    val cleanNum = s.replace("_", "")
    cleanNum.toLongOrNull()?.let { return it }
    cleanNum.toDoubleOrNull()?.let { if (!it.isNaN() && !it.isInfinite()) return it }
    if (s.startsWith("[") && s.endsWith("]")) {
        try { return JSONArray(s) } catch (_: Exception) {}
    }
    return unquoteLiteral(s)
}

// ------------------------------------------------------------------ output text processing (\r and ANSI)

/**
 * Collapses carriage returns (`\r`) like a terminal / Jupyter frontend:
 * - `\r\n` is a normal newline.
 * - A lone `\r` resets the cursor to column 0 of the current line, so progress bars (`tqdm`)
 *   overwrite the line instead of piling up hundreds of fragments.
 */
fun collapseCarriageReturns(text: String): String {
    if (!text.contains('\r')) return text
    val normalized = text.replace("\r\n", "\n")
    val out = StringBuilder(normalized.length)
    val lines = normalized.split('\n')
    for (idx in lines.indices) {
        val line = lines[idx]
        if (line.contains('\r')) {
            val parts = line.split('\r')
            // Keep the last non-empty overwrite, or empty if all empty
            var buf = CharArray(0)
            for (p in parts) {
                if (p.isEmpty()) continue
                if (p.length >= buf.size) {
                    buf = p.toCharArray()
                } else {
                    for (j in p.indices) buf[j] = p[j]
                }
            }
            out.append(String(buf))
        } else {
            out.append(line)
        }
        if (idx < lines.lastIndex) out.append('\n')
    }
    return out.toString()
}

private val ANSI_REGEX = Regex("\u001B(?:\\[[0-9;?]*[ -/]*[@-~]|\\][^\u0007\u001B]*(?:\u0007|\u001B\\\\))")

/** Strips ANSI CSI/OSC escape sequences (e.g. from Jupyter error tracebacks). */
fun stripAnsi(text: String): String = ANSI_REGEX.replace(text, "")

data class AnsiSpan(
    val text: String,
    val colorCode: Int? = null, // 30..37, 90..97
    val bold: Boolean = false,
)

private val SGR_REGEX = Regex("\u001B\\[([0-9;]*)m")

/** Parses SGR ANSI color codes into spans so tracebacks can be colored cleanly in Compose. */
fun parseAnsiSpans(text: String): List<AnsiSpan> {
    val cleanNonSgr = text.replace(Regex("\u001B\\[(?![0-9;]*m)[0-9;?]*[ -/]*[@-~]"), "")
    val out = ArrayList<AnsiSpan>()
    var fg: Int? = null
    var bold = false
    var pos = 0
    for (m in SGR_REGEX.findAll(cleanNonSgr)) {
        if (m.range.first > pos) {
            out += AnsiSpan(cleanNonSgr.substring(pos, m.range.first), fg, bold)
        }
        val params = m.groupValues[1]
        if (params.isEmpty()) {
            fg = null; bold = false
        } else {
            for (tok in params.split(';')) {
                when (val code = tok.toIntOrNull() ?: 0) {
                    0 -> { fg = null; bold = false }
                    1 -> bold = true
                    22 -> bold = false
                    39 -> fg = null
                    in 30..37, in 90..97 -> fg = code
                }
            }
        }
        pos = m.range.last + 1
    }
    if (pos < cleanNonSgr.length) {
        out += AnsiSpan(cleanNonSgr.substring(pos), fg, bold)
    }
    return out
}

// ------------------------------------------------------------------ chart downsampling & axis math

data class AxisScale(
    val min: Double,
    val max: Double,
    val ticks: List<Double>,
)

/**
 * Largest-Triangle-Three-Buckets (LTTB) downsampling for metric series.
 * Preserves first and last points and the visual shape of the curve.
 */
fun downsampleMetrics(points: List<MetricPoint>, maxPoints: Int = 200): List<MetricPoint> {
    if (maxPoints < 3 || points.size <= maxPoints) return points
    val out = ArrayList<MetricPoint>(maxPoints)
    out += points.first()
    val bucketSize = (points.size - 2).toDouble() / (maxPoints - 2)
    var aIndex = 0

    for (i in 0 until maxPoints - 2) {
        val avgStart = floor((i + 1) * bucketSize).toInt() + 1
        val avgEnd = minOf(floor((i + 2) * bucketSize).toInt() + 1, points.size)
        var avgX = 0.0
        var avgY = 0.0
        val avgCount = (avgEnd - avgStart).coerceAtLeast(1)
        for (j in avgStart until avgEnd) {
            avgX += points[j].step
            avgY += points[j].value
        }
        avgX /= avgCount
        avgY /= avgCount

        val rangeStart = floor(i * bucketSize).toInt() + 1
        val rangeEnd = minOf(floor((i + 1) * bucketSize).toInt() + 1, points.size - 1)
        val pa = points[aIndex]
        var maxArea = -1.0
        var bestIdx = rangeStart
        for (j in rangeStart until rangeEnd) {
            val pj = points[j]
            val area = abs((pa.step - avgX) * (pj.value - pa.value) - (pa.step - pj.step) * (avgY - pa.value)) * 0.5
            if (area > maxArea) {
                maxArea = area
                bestIdx = j
            }
        }
        out += points[bestIdx]
        aIndex = bestIdx
    }
    out += points.last()
    return out
}

/** Computes nice axis min, max, and tick locations for a numeric range. */
fun niceAxisScale(rawMin: Double, rawMax: Double, targetTicks: Int = 4): AxisScale {
    if (rawMin.isNaN() || rawMax.isNaN()) return AxisScale(0.0, 1.0, listOf(0.0, 0.5, 1.0))
    var lo = minOf(rawMin, rawMax)
    var hi = maxOf(rawMin, rawMax)
    if (hi - lo <= 1e-12 * maxOf(1.0, abs(hi))) {
        val pad = if (abs(lo) > 1e-9) abs(lo) * 0.1 else 1.0
        lo -= pad
        hi += pad
    }
    val range = niceNum(hi - lo, round = false)
    val step = niceNum(range / (targetTicks - 1).coerceAtLeast(1), round = true)
    val niceMin = floor(lo / step) * step
    val niceMax = ceil(hi / step) * step
    val ticks = ArrayList<Double>()
    var v = niceMin
    var guard = 0
    while (v <= niceMax + step * 0.5 && guard < 16) {
        val cleaned = if (abs(v) < step * 1e-9) 0.0 else v
        ticks += cleaned
        v += step
        guard++
    }
    return AxisScale(niceMin, niceMax, ticks)
}

private fun niceNum(range: Double, round: Boolean): Double {
    if (range <= 0.0) return 1.0
    val exp = floor(log10(range))
    val frac = range / 10.0.pow(exp)
    val niceFrac = if (round) {
        when {
            frac < 1.5 -> 1.0
            frac < 3.0 -> 2.0
            frac < 7.0 -> 5.0
            else -> 10.0
        }
    } else {
        when {
            frac <= 1.0 -> 1.0
            frac <= 2.0 -> 2.0
            frac <= 5.0 -> 5.0
            else -> 10.0
        }
    }
    return niceFrac * 10.0.pow(exp)
}

/** Finds the point in [points] closest in step to [targetStep]. */
fun nearestMetricPoint(points: List<MetricPoint>, targetStep: Double): MetricPoint? {
    if (points.isEmpty()) return null
    var best = points.first()
    var bestDist = abs(best.step - targetStep)
    for (p in points) {
        val d = abs(p.step - targetStep)
        if (d < bestDist) {
            best = p
            bestDist = d
        }
    }
    return best
}

// ------------------------------------------------------------------ server-sent events

/** Feeds lines of `text/event-stream` in, gets (event, data) frames out. Comments (": ping") are skipped. */
class SseParser {
    private var event = ""
    private val data = StringBuilder()

    fun line(raw: String): Pair<String, String>? {
        val line = raw.trimEnd('\r')
        if (line.isEmpty()) {
            if (data.isEmpty() && event.isEmpty()) return null
            val out = (event.ifEmpty { "message" }) to data.toString().removeSuffix("\n")
            event = ""; data.clear()
            return out
        }
        if (line.startsWith(":")) return null
        val field = line.substringBefore(':')
        val value = line.substringAfter(':', "").removePrefix(" ")
        when (field) {
            "event" -> event = value
            "data" -> data.append(value).append('\n')
        }
        return null
    }
}

/** Seconds to wait before reconnecting after [failures] failures in a row: 2, 4, 8 ... 60. */
fun backoff(failures: Int): Long = minOf(60L, 1L shl failures.coerceIn(1, 6))

// ------------------------------------------------------------------ time

fun instant(iso: String?): Instant? = try {
    if (iso.isNullOrBlank()) null else Instant.parse(iso)
} catch (_: Exception) {
    try { java.time.OffsetDateTime.parse(iso).toInstant() } catch (_: Exception) { null }
}

fun shortTime(iso: String?, now: Instant = Instant.now(), zone: ZoneId = ZoneId.systemDefault()): String {
    val t = instant(iso)?.atZone(zone) ?: return ""
    val n = now.atZone(zone)
    return when {
        t.toLocalDate() == n.toLocalDate() -> t.format(DateTimeFormatter.ofPattern("HH:mm"))
        Duration.between(t, n).toDays() < 6 && t.isBefore(n) -> t.format(DateTimeFormatter.ofPattern("EEE", Locale.ENGLISH))
        t.year == n.year -> t.format(DateTimeFormatter.ofPattern("MMM d", Locale.ENGLISH))
        else -> t.format(DateTimeFormatter.ISO_LOCAL_DATE)
    }
}

fun relativeTime(iso: String?, now: Instant = Instant.now()): String {
    val t = instant(iso) ?: return "never"
    val s = Duration.between(t, now).seconds
    val a = abs(s)
    val words = when {
        a < 60 -> return if (s >= 0) "just now" else "in under a minute"
        a < 3600 -> "${a / 60}m"
        a < 86400 -> "${a / 3600}h"
        else -> "${a / 86400}d"
    }
    return if (s >= 0) "$words ago" else "in $words"
}
