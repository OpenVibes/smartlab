package com.openvibes.smartlab.ui

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Cloud
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Hub
import androidx.compose.material.icons.outlined.Inventory2
import androidx.compose.material.icons.outlined.Memory
import androidx.compose.material.icons.outlined.PlayCircleOutline
import androidx.compose.material.icons.outlined.Science
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Terminal
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.Md
import com.openvibes.smartlab.MdBlock
import com.openvibes.smartlab.MdColors
import com.openvibes.smartlab.MediaHelper
import com.openvibes.smartlab.NbOutput
import com.openvibes.smartlab.Screen
import com.openvibes.smartlab.annotate
import com.openvibes.smartlab.collapseCarriageReturns
import com.openvibes.smartlab.parseAnsiSpans

val CardRadius = RoundedCornerShape(8.dp)
val ChipRadius = RoundedCornerShape(6.dp)

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = C.accent,
    unfocusedBorderColor = C.line2,
    focusedContainerColor = C.surface,
    unfocusedContainerColor = C.surface,
    focusedTextColor = C.text,
    unfocusedTextColor = C.text,
    focusedLabelColor = C.accent,
    unfocusedLabelColor = C.muted,
    cursorColor = C.accent,
)

@Composable
fun switchColors() = SwitchDefaults.colors(
    checkedThumbColor = C.accentInk,
    checkedTrackColor = C.accent,
    uncheckedThumbColor = C.muted,
    uncheckedTrackColor = C.raised,
    uncheckedBorderColor = C.line2,
)

@Composable
fun Kicker(text: String, modifier: Modifier = Modifier, color: Color = C.muted) {
    Text(
        text.uppercase(),
        fontFamily = Mono,
        fontSize = 10.5.sp,
        letterSpacing = 0.8.sp,
        color = color,
        modifier = modifier,
    )
}

@Composable
fun Pill(
    text: String,
    color: Color = C.muted,
    bg: Color = C.raised,
    border: Color = C.line,
    mono: Boolean = false,
    modifier: Modifier = Modifier,
) {
    Text(
        text = text,
        color = color,
        fontFamily = if (mono) Mono else null,
        fontSize = 11.sp,
        fontWeight = FontWeight.Medium,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
        modifier = modifier
            .clip(RoundedCornerShape(4.dp))
            .background(bg)
            .border(1.dp, border, RoundedCornerShape(4.dp))
            .padding(horizontal = 6.dp, vertical = 2.dp),
    )
}

/** Status indicator dot. Pulses ONLY while [pulsing] is true (running state). */
@Composable
fun StatusDot(
    color: Color,
    pulsing: Boolean = false,
    size: Dp = 8.dp,
    modifier: Modifier = Modifier,
) {
    val alpha = if (pulsing) {
        val transition = rememberInfiniteTransition(label = "runPulse")
        val a by transition.animateFloat(
            initialValue = 1f,
            targetValue = 0.28f,
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 850),
                repeatMode = RepeatMode.Reverse,
            ),
            label = "dotAlpha",
        )
        a
    } else {
        1f
    }
    Box(
        modifier
            .size(size)
            .alpha(alpha)
            .clip(CircleShape)
            .background(color)
    )
}

fun runtimeKindIcon(kind: String): ImageVector = when (kind.lowercase()) {
    "machine" -> Icons.Outlined.Computer
    "ssh" -> Icons.Outlined.Terminal
    "colab" -> Icons.Outlined.Cloud
    "kaggle" -> Icons.Outlined.Science
    else -> Icons.Outlined.Hub
}

fun runtimeKindLabel(kind: String): String = when (kind.lowercase()) {
    "machine" -> "Machine"
    "ssh" -> "SSH"
    "colab" -> "Colab"
    "kaggle" -> "Kaggle"
    else -> kind.replaceFirstChar { it.uppercase() }
}

@Composable
fun RootTopBar(
    title: String,
    badge: String = "",
    onSettings: () -> Unit,
    extraActions: @Composable () -> Unit = {},
) {
    Column(Modifier.fillMaxWidth().background(C.bg).statusBarsPadding()) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 8.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(title, color = C.text, fontSize = 20.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.3).sp)
            if (badge.isNotEmpty()) {
                Spacer(Modifier.width(8.dp))
                Pill(badge, color = C.accent, bg = C.accentSoft, border = C.accent.copy(alpha = 0.4f), mono = true)
            }
            Spacer(Modifier.weight(1f))
            extraActions()
            IconButton(onClick = onSettings) {
                Icon(Icons.Outlined.Settings, contentDescription = "Settings", tint = C.muted, modifier = Modifier.size(21.dp))
            }
        }
        HorizontalDivider(color = C.line)
    }
}

@Composable
fun DetailTopBar(
    title: String,
    subtitle: String = "",
    onBack: () -> Unit,
    actions: @Composable () -> Unit = {},
) {
    Column(Modifier.fillMaxWidth().background(C.bg).statusBarsPadding()) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(start = 4.dp, end = 8.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = "Back", tint = C.text)
            }
            Column(Modifier.weight(1f)) {
                Text(
                    title,
                    color = C.text,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (subtitle.isNotEmpty()) {
                    Text(
                        subtitle,
                        color = C.muted,
                        fontSize = 12.sp,
                        fontFamily = Mono,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            actions()
        }
        HorizontalDivider(color = C.line)
    }
}

@Composable
fun BottomNav(
    active: Screen,
    activeRunsCount: Int,
    onSelect: (Screen) -> Unit,
) {
    Column(Modifier.fillMaxWidth().background(C.surface)) {
        HorizontalDivider(color = C.line)
        Row(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 4.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
        ) {
            NavItem(
                label = "Runs",
                icon = Icons.Outlined.PlayCircleOutline,
                selected = active is Screen.Runs,
                badge = activeRunsCount,
                onClick = { onSelect(Screen.Runs) },
                modifier = Modifier.weight(1f),
            )
            NavItem(
                label = "Notebooks",
                icon = Icons.Outlined.Description,
                selected = active is Screen.Notebooks,
                onClick = { onSelect(Screen.Notebooks) },
                modifier = Modifier.weight(1f),
            )
            NavItem(
                label = "Runtimes",
                icon = Icons.Outlined.Memory,
                selected = active is Screen.Runtimes,
                onClick = { onSelect(Screen.Runtimes) },
                modifier = Modifier.weight(1f),
            )
            NavItem(
                label = "Models",
                icon = Icons.Outlined.Inventory2,
                selected = active is Screen.Models,
                onClick = { onSelect(Screen.Models) },
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
private fun NavItem(
    label: String,
    icon: ImageVector,
    selected: Boolean,
    badge: Int = 0,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tint = if (selected) C.accent else C.muted
    Column(
        modifier
            .clip(ChipRadius)
            .clickable(onClick = onClick)
            .padding(vertical = 6.dp, horizontal = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box {
            Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(20.dp))
            if (badge > 0) {
                Box(
                    Modifier
                        .align(Alignment.TopEnd)
                        .padding(start = 14.dp)
                        .size(7.dp)
                        .clip(CircleShape)
                        .background(C.accent)
                )
            }
        }
        Spacer(Modifier.height(3.dp))
        Text(
            label,
            color = tint,
            fontSize = 11.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
        )
    }
}

@Composable
fun FlatProgressBar(
    fraction: Float,
    color: Color = C.accent,
    trackColor: Color = C.raised,
    height: Dp = 5.dp,
    modifier: Modifier = Modifier,
) {
    val f = fraction.coerceIn(0f, 1f)
    Box(
        modifier
            .fillMaxWidth()
            .height(height)
            .clip(RoundedCornerShape(2.dp))
            .background(trackColor)
    ) {
        if (f > 0f) {
            Box(
                Modifier
                    .fillMaxWidth(f)
                    .height(height)
                    .background(color)
            )
        }
    }
}

@Composable
fun ErrorBanner(message: String, modifier: Modifier = Modifier, onRetry: (() -> Unit)? = null) {
    Row(
        modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp)
            .clip(CardRadius)
            .background(C.failedSoft)
            .border(1.dp, C.failed.copy(alpha = 0.4f), CardRadius)
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(message, color = C.text, fontSize = 13.sp, modifier = Modifier.weight(1f))
        if (onRetry != null) {
            TextButton(onClick = onRetry) {
                Text("Retry", color = C.failed, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Composable
fun EmptyState(title: String, detail: String = "", modifier: Modifier = Modifier) {
    Column(
        modifier.fillMaxWidth().padding(horizontal = 28.dp, vertical = 48.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(title, color = C.text, fontSize = 15.5.sp, fontWeight = FontWeight.Medium)
        if (detail.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text(detail, color = C.muted, fontSize = 13.sp)
        }
    }
}

/** Flat filter chip matching Smart Lab's dark aesthetic. */
@Composable
fun FilterChipFlat(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Text(
        label,
        color = if (selected) C.accent else C.muted,
        fontSize = 12.5.sp,
        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
        maxLines = 1,
        modifier = modifier
            .clip(ChipRadius)
            .background(if (selected) C.accentSoft else C.surface)
            .border(1.dp, if (selected) C.accent.copy(alpha = 0.55f) else C.line, ChipRadius)
            .clickable(onClick = onClick)
            .padding(horizontal = 11.dp, vertical = 6.dp),
    )
}

/** Markdown renderer using Md.blocks + Compose AnnotatedString. */
@Composable
fun MarkdownView(text: String, modifier: Modifier = Modifier, color: Color = C.text) {
    val blocks = remember(text) { Md.blocks(text) }
    val colors = remember(color) { MdColors(text = color, link = C.accent, codeBg = C.raised, codeText = C.text) }
    SelectionContainer(modifier) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (b in blocks) {
                when (b) {
                    is MdBlock.Heading -> {
                        val size = when (b.level) {
                            1 -> 19.sp
                            2 -> 17.sp
                            3 -> 15.5.sp
                            else -> 14.5.sp
                        }
                        Text(
                            annotate(b.runs, colors),
                            color = C.text,
                            fontSize = size,
                            lineHeight = (size.value + 6f).sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(top = 2.dp),
                        )
                    }
                    is MdBlock.Para -> Text(
                        annotate(b.runs, colors),
                        color = color,
                        fontSize = 14.5.sp,
                        lineHeight = 21.sp,
                    )
                    is MdBlock.Item -> Row(Modifier.padding(start = (b.depth * 14).dp)) {
                        Text(
                            b.mark,
                            color = C.muted,
                            fontSize = 14.sp,
                            lineHeight = 21.sp,
                            modifier = Modifier.width(if (b.mark.length > 1) 26.dp else 18.dp),
                        )
                        Text(
                            annotate(b.runs, colors),
                            color = color,
                            fontSize = 14.5.sp,
                            lineHeight = 21.sp,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    is MdBlock.Quote -> Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(ChipRadius)
                            .background(C.surface)
                            .border(1.dp, C.line, ChipRadius)
                            .padding(horizontal = 10.dp, vertical = 8.dp)
                    ) {
                        Box(Modifier.width(2.dp).height(18.dp).background(C.accent))
                        Spacer(Modifier.width(10.dp))
                        Text(
                            annotate(b.runs, colors),
                            color = C.muted,
                            fontSize = 14.sp,
                            lineHeight = 20.sp,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    is MdBlock.Code -> Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(ChipRadius)
                            .background(C.bg)
                            .border(1.dp, C.line, ChipRadius)
                    ) {
                        if (b.lang.isNotEmpty()) {
                            Text(b.lang, fontFamily = Mono, fontSize = 10.sp, color = C.faint, modifier = Modifier.padding(start = 10.dp, top = 5.dp))
                        }
                        Box(Modifier.horizontalScroll(rememberScrollState()).padding(10.dp)) {
                            Text(b.text, fontFamily = Mono, fontSize = 12.sp, lineHeight = 17.sp, color = C.text)
                        }
                    }
                    is MdBlock.Table -> Box(
                        Modifier
                            .fillMaxWidth()
                            .clip(ChipRadius)
                            .background(C.bg)
                            .border(1.dp, C.line, ChipRadius)
                            .horizontalScroll(rememberScrollState())
                            .padding(10.dp)
                    ) {
                        Text(b.text, fontFamily = Mono, fontSize = 11.5.sp, lineHeight = 17.sp, color = C.text)
                    }
                    MdBlock.Rule -> HorizontalDivider(color = C.line2, modifier = Modifier.padding(vertical = 3.dp))
                }
            }
        }
    }
}

/** Converts ANSI-escaped text to a colored AnnotatedString for error tracebacks and stream outputs. */
fun ansiAnnotatedString(text: String, defaultColor: Color = C.text): AnnotatedString {
    val spans = parseAnsiSpans(text)
    return buildAnnotatedString {
        for (s in spans) {
            val col = when (s.colorCode) {
                30, 90 -> C.muted
                31, 91 -> C.failed
                32, 92 -> C.mint
                33, 93 -> C.amber
                34, 94 -> Color(0xFF6BA6FF)
                35, 95 -> Color(0xFFD58BE8)
                36, 96 -> Color(0xFF56D2DC)
                37, 97 -> C.text
                else -> defaultColor
            }
            withStyle(
                SpanStyle(
                    color = col,
                    fontWeight = if (s.bold) FontWeight.SemiBold else null,
                )
            ) {
                append(s.text)
            }
        }
    }
}

/** Renders a list of Jupyter outputs (stream with \r handling, colored error traceback, base64 images, text/plain). */
@Composable
fun OutputsColumn(
    outputs: List<NbOutput>,
    onImageTap: ((Bitmap) -> Unit)? = null,
) {
    if (outputs.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        for (out in outputs) {
            when (out) {
                is NbOutput.Stream -> {
                    val cleaned = remember(out.text) { collapseCarriageReturns(out.text).trimEnd('\n') }
                    if (cleaned.isEmpty()) continue
                    val isErr = out.name == "stderr"
                    val annotated = remember(cleaned, isErr) {
                        ansiAnnotatedString(cleaned, if (isErr) C.amber else C.text)
                    }
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .clip(ChipRadius)
                            .background(if (isErr) C.amberSoft else C.bg)
                            .border(1.dp, if (isErr) C.amber.copy(alpha = 0.35f) else C.line, ChipRadius)
                            .horizontalScroll(rememberScrollState())
                            .padding(horizontal = 10.dp, vertical = 8.dp)
                    ) {
                        SelectionContainer {
                            Text(annotated, fontFamily = Mono, fontSize = 11.5.sp, lineHeight = 16.5.sp)
                        }
                    }
                }
                is NbOutput.Error -> {
                    val tb = remember(out) {
                        val joined = if (out.traceback.isNotEmpty()) out.traceback.joinToString("\n")
                        else "${out.ename}: ${out.evalue}"
                        ansiAnnotatedString(collapseCarriageReturns(joined), C.failed)
                    }
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(ChipRadius)
                            .background(C.failedSoft)
                            .border(1.dp, C.failed.copy(alpha = 0.4f), ChipRadius)
                            .padding(10.dp)
                    ) {
                        Text(
                            "${out.ename}: ${out.evalue}",
                            color = C.failed,
                            fontFamily = Mono,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        if (out.traceback.isNotEmpty()) {
                            Spacer(Modifier.height(6.dp))
                            Box(Modifier.horizontalScroll(rememberScrollState())) {
                                SelectionContainer {
                                    Text(tb, fontFamily = Mono, fontSize = 11.sp, lineHeight = 16.sp)
                                }
                            }
                        }
                    }
                }
                is NbOutput.Display -> {
                    val imgB64 = out.data["image/png"] ?: out.data["image/jpeg"]
                    val plain = out.data["text/plain"]
                    if (imgB64 != null) {
                        Base64ImageOutput(imgB64, onTap = onImageTap)
                    } else if (!plain.isNullOrBlank()) {
                        Box(
                            Modifier
                                .fillMaxWidth()
                                .clip(ChipRadius)
                                .background(C.bg)
                                .border(1.dp, C.line, ChipRadius)
                                .horizontalScroll(rememberScrollState())
                                .padding(horizontal = 10.dp, vertical = 8.dp)
                        ) {
                            SelectionContainer {
                                Text(
                                    collapseCarriageReturns(plain).trimEnd('\n'),
                                    fontFamily = Mono,
                                    fontSize = 11.5.sp,
                                    lineHeight = 16.5.sp,
                                    color = C.text,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Base64ImageOutput(b64: String, onTap: ((Bitmap) -> Unit)?) {
    var bmp by remember(b64) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(b64) {
        bmp = MediaHelper.decodeBase64Bitmap(b64)
    }
    bmp?.let { bitmap ->
        Box(
            Modifier
                .fillMaxWidth()
                .clip(ChipRadius)
                .background(Color.White)
                .border(1.dp, C.line, ChipRadius)
                .let { m -> if (onTap != null) m.clickable { onTap(bitmap) } else m }
                .padding(4.dp)
        ) {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = "Cell image output",
                contentScale = ContentScale.FillWidth,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

fun openWeb(context: Context, url: String) {
    val clean = url.trim()
    if (!clean.startsWith("http://", true) && !clean.startsWith("https://", true)) return
    try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(clean)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (_: Exception) {
    }
}
