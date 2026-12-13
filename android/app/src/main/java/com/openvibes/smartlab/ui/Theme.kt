package com.openvibes.smartlab.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** Dark-only palette matching the Smart Lab web app: flat surfaces, 8 dp radii, no gradients or glows. */
object C {
    val bg = Color(0xFF0D0E10)
    val surface = Color(0xFF15171A)
    val raised = Color(0xFF1B1E22)
    val line = Color(0xFF26292E)
    val line2 = Color(0xFF33373E)
    val text = Color(0xFFECEAE6)
    val muted = Color(0xFF8D9098)
    val faint = Color(0xFF5D616A)

    val accent = Color(0xFFFF6A2B)
    val accentInk = Color(0xFF0D0E10)
    val accentSoft = Color(0xFF2B1912)

    val mint = Color(0xFF3DD68C)
    val mintSoft = Color(0xFF11261C)

    val failed = Color(0xFFFF5A5F)
    val failedSoft = Color(0xFF2B1416)

    val amber = Color(0xFFF5B544)
    val amberSoft = Color(0xFF292011)

    fun runStatusColor(status: String): Color = when (status) {
        "running" -> accent
        "queued", "starting" -> amber
        "succeeded", "ok" -> mint
        "failed", "error" -> failed
        else -> muted
    }

    fun runStatusSoft(status: String): Color = when (status) {
        "running" -> accentSoft
        "queued", "starting" -> amberSoft
        "succeeded", "ok" -> mintSoft
        "failed", "error" -> failedSoft
        else -> raised
    }

    fun runtimeStateColor(state: String): Color = when (state) {
        "ready" -> mint
        "busy" -> accent
        "waiting", "connecting" -> amber
        "failed", "needs key" -> failed
        else -> muted
    }

    fun runtimeStateSoft(state: String): Color = when (state) {
        "ready" -> mintSoft
        "busy" -> accentSoft
        "waiting", "connecting" -> amberSoft
        "failed", "needs key" -> failedSoft
        else -> raised
    }

    fun stageColor(stage: String): Color = when (stage) {
        "best" -> mint
        "candidate" -> amber
        "archived" -> muted
        else -> faint
    }

    fun stageSoft(stage: String): Color = when (stage) {
        "best" -> mintSoft
        "candidate" -> amberSoft
        else -> raised
    }
}

val Mono = FontFamily.Monospace

@Composable
fun SmartLabTheme(content: @Composable () -> Unit) {
    val scheme = darkColorScheme(
        primary = C.accent,
        onPrimary = C.accentInk,
        primaryContainer = C.accentSoft,
        onPrimaryContainer = C.accent,
        secondary = C.mint,
        onSecondary = C.accentInk,
        secondaryContainer = C.raised,
        onSecondaryContainer = C.text,
        background = C.bg,
        onBackground = C.text,
        surface = C.bg,
        onSurface = C.text,
        surfaceVariant = C.surface,
        onSurfaceVariant = C.muted,
        surfaceContainerLowest = C.bg,
        surfaceContainerLow = C.surface,
        surfaceContainer = C.surface,
        surfaceContainerHigh = C.raised,
        surfaceContainerHighest = C.raised,
        outline = C.line2,
        outlineVariant = C.line,
        error = C.failed,
        onError = C.bg,
    )
    val base = Typography()
    val type = base.copy(
        headlineSmall = base.headlineSmall.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.4).sp, color = C.text),
        titleLarge = base.titleLarge.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.2).sp, color = C.text),
        titleMedium = base.titleMedium.copy(fontWeight = FontWeight.SemiBold, color = C.text),
        labelSmall = TextStyle(fontFamily = Mono, fontSize = 11.sp, letterSpacing = 0.7.sp, color = C.muted),
    )
    MaterialTheme(colorScheme = scheme, typography = type, content = content)
}
