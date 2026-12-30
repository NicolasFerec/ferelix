package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.*

val Highlight = Color(0xff70afff)

enum class Glyph(val path: String, val filled: Boolean = false) {
    TV("M2 7H22V21H2Z M8 2L12 7L17 2"),
    Star("M12 2L15 9L22 10L17 15L18 22L12 18L6 22L7 15L2 10L9 9Z"),
    Music("M9 18V5L21 3V16M9 18A3 3 0 1 1 3 18A3 3 0 1 1 9 18M21 16A3 3 0 1 1 15 16A3 3 0 1 1 21 16"),
    Family("M15 20V18A4 4 0 0 0 11 14H7A4 4 0 0 0 3 18V20M13 7A4 4 0 1 1 5 7A4 4 0 1 1 13 7M17 4A4 4 0 0 1 17 11M18 14Q22 15 22 20"),
    Folder("M2 5H10L12 8H22V20H2Z"),
    Globe("M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M2 12H22M12 2Q3 12 12 22Q21 12 12 2Z"),
    Heart("M12 21L4 13C-2 6 6 0 12 6C18 0 26 6 20 13Z"),
    Calendar("M4 5H20V21H4ZM4 10H20M8 3V7M16 3V7"),
    Home("M3 10L12 3L21 10V21H15V14H9V21H3Z"),
    Bookmark("M5 3H19V21L12 16L5 21Z"),
    Library("M3 4V20M8 4V20M13 4V20M17 4L21 20"),
    Play("M6 4L20 12L6 20Z", true),
    Next("M5 5V19L16 12ZM17 5H20V19H17Z", true),
    Forward("M2 5V19L12 12ZM12 5V19L22 12Z", true),
    Rewind("M22 5V19L12 12ZM12 5V19L2 12Z", true),
    Pause("M5 4H10V20H5ZM14 4H19V20H14Z", true),
    Audio("M3 9H7L12 5V19L7 15H3ZM16 9Q19 12 16 15M19 6Q25 12 19 18"),
    Captions(
        "M4 4H20Q22 4 22 6V18Q22 20 20 20H4Q2 20 2 18V6Q2 4 4 4ZM10 10Q6 8 6 12Q6 16 10 14M18 10Q14 8 14 12Q14 16 18 14"
    ),
    Picture("M12 2A10 10 0 1 1 12 22A10 10 0 1 1 12 2ZM12 5A7 7 0 0 0 12 19Z", true),
    Quality(
        "M4 4H20Q22 4 22 6V16Q22 18 20 18H4Q2 18 2 16V6Q2 4 4 4ZM8 21H16M6 14V12M10 14V10M14 14V8M18 14V7"
    ),
    Report("M5 22V3H14L15 6H21V16H13L12 13H5"),
    Info("M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M12 16V11H11M12 7V7.3"),
    Close("M5 5L19 19M19 5L5 19"),
    Search("M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10M15 15L21 21"),
    Settings(
        "M3 6H7M11 6H21M3 12H13M17 12H21M3 18H6M10 18H21M11 6A2 2 0 1 1 7 6A2 2 0 1 1 11 6M17 12A2 2 0 1 1 13 12A2 2 0 1 1 17 12M10 18A2 2 0 1 1 6 18A2 2 0 1 1 10 18"
    ),
    Plus("M5 12H19M12 5V19"),
    Minus("M5 12H19"),
    Seen("M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M8 12L10.5 14.5L16 9"),
    Trailer("M3 5H21V19H3ZM3 10H21M6 5L9 10M12 5L15 10M18 5L21 10"),
    Arrow("M20 12H4M11 5L4 12L11 19"),
    Right("M9 4.5L16.5 12L9 19.5"),
    Down("M6 9L12 15L18 9"),
    Up("M6 15L12 9L18 15"),
    AudioTrack(
        "M11 4Q12 4 12 5V19Q12 21 10 20L5 15.6H2.4Q1.2 15.6 1.2 14.4V9.6Q1.2 8.4 2.4 8.4H5L10 4ZM17.6 3.5A1.2 1.2 0 0 1 19.3 3.5A12 12 0 0 1 19.3 20.5A1.2 1.2 0 0 1 17.6 18.8A9.6 9.6 0 0 0 17.6 5.2A1.2 1.2 0 0 1 17.6 3.5ZM14.2 6.9A1.2 1.2 0 0 1 15.9 6.9A7.2 7.2 0 0 1 15.9 17.1A1.2 1.2 0 0 1 14.2 15.4A4.8 4.8 0 0 0 14.2 8.6A1.2 1.2 0 0 1 14.2 6.9Z",
        true,
    ),
    VideoTrack(
        "M4 3.6H20Q22.2 3.6 22.2 6V15Q22.2 17.4 20 17.4H4Q1.8 17.4 1.8 15V6Q1.8 3.6 4 3.6M8.4 21H15.6"
    ),
    SubtitleTrack(
        "M4 3.6H20Q22.2 3.6 22.2 6V18Q22.2 20.4 20 20.4H4Q1.8 20.4 1.8 18V6Q1.8 3.6 4 3.6M6 12H8.4M12 12H18M6 15.6H13.2M16.8 15.6H18"
    ),
    Person("M17 8A5 5 0 1 1 7 8A5 5 0 1 1 17 8M2 22A10 8 0 0 1 22 22Z", true),
    Check("M4 12L10 18L21 6"),
    Restart("M4 5V11H10M4 11A8 8 0 1 1 6 18"),
}

@Composable
fun Symbol(icon: Glyph, tint: Color, size: Dp = 18.dp) {
    val path = remember(icon) { PathParser().parsePathString(icon.path).toPath() }
    Canvas(Modifier.size(size)) {
        scale(
            this.size.width / 24f,
            this.size.height / 24f,
            pivot = androidx.compose.ui.geometry.Offset.Zero,
        ) {
            drawPath(
                path,
                tint,
                style =
                    if (icon.filled) Fill
                    else Stroke(1.9f, cap = StrokeCap.Round, join = StrokeJoin.Round),
            )
        }
    }
}

@Composable
internal fun TrackBadges(
    technologies: List<String>,
    ink: Color = LocalContentColor.current,
    fontSize: TextUnit = 14.sp,
    lineHeight: TextUnit = TextUnit.Unspecified,
) {
    for (name in technologies) {
        Row(
            Modifier.padding(start = 7.dp)
                .clearAndSetSemantics { contentDescription = name },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (name.startsWith("Dolby ")) {
                val mark = remember {
                    PathParser().parsePathString(
                        "M0 0h4a7 7 0 0 1 0 14H0zM25 0h-4a7 7 0 0 0 0 14h4z"
                    ).toPath()
                }
                // Match Roboto capital height and respect the system font scale.
                val capHeight = with(LocalDensity.current) { fontSize.toDp() * 0.71f }
                Canvas(Modifier.size(capHeight * (25f / 14f), capHeight)) {
                    scale(size.width / 25f, size.height / 14f, androidx.compose.ui.geometry.Offset.Zero) {
                        drawPath(mark, ink)
                    }
                }
                Spacer(Modifier.width(3.dp))
            }
            Text(
                name.removePrefix("Dolby ").uppercase(),
                color = ink,
                fontSize = fontSize,
                fontWeight = FontWeight.ExtraBold,
                lineHeight = lineHeight,
                maxLines = 1,
            )
        }
    }
}

@Composable
internal fun RowScope.TrackLabel(
    label: String,
    technologies: List<String>,
    afterLanguage: Boolean,
    fontSize: TextUnit,
    tint: Color = LocalContentColor.current,
    weight: FontWeight? = null,
    lineHeight: TextUnit = TextUnit.Unspecified,
    lines: Int = 1,
    fill: Boolean = false,
    modifier: Modifier = Modifier.weight(1f, fill = fill),
) {
    // The first segment includes the language and optional dubbing variant.
    val split = if (afterLanguage && technologies.isNotEmpty()) label.indexOf(" · ") else -1
    val style = LocalTextStyle.current.copy(
        color = tint,
        fontSize = fontSize,
        fontWeight = weight ?: LocalTextStyle.current.fontWeight,
        lineHeight = lineHeight,
    )
    if (split > 0) {
        Text(label.take(split), style = style, maxLines = 1, overflow = TextOverflow.Ellipsis)
        TrackBadges(technologies, tint, fontSize, lineHeight)
    }
    Text(
        if (split > 0) label.drop(split) else label,
        modifier,
        style = style,
        maxLines = lines,
        overflow = TextOverflow.Ellipsis,
    )
    if (split <= 0) TrackBadges(technologies, tint, fontSize, lineHeight)
}

@Composable
fun Action(
    label: String,
    modifier: Modifier = Modifier,
    primary: Boolean = false,
    icon: Glyph? = null,
    iconOnly: Boolean = false,
    flag: String? = null,
    technologies: List<String> = emptyList(),
    afterLanguage: Boolean = false,
    click: () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    val tint =
        when {
            focused -> Highlight
            primary -> Color.White
            else -> Color(0xffe1e6ef)
        }
    Row(
        modifier
            .onFocusChanged { focused = it.isFocused }
            .semantics { if (iconOnly) contentDescription = label }
            .clickable(
                interactionSource = null,
                indication = null,
                role = Role.Button,
                onClick = click,
            )
            .heightIn(min = if (mobile()) 48.dp else 36.dp)
            .widthIn(min = if (mobile() && iconOnly) 48.dp else 0.dp)
            .drawBehind {
                if (focused)
                    drawRoundRect(
                        Highlight,
                        androidx.compose.ui.geometry.Offset(4.dp.toPx(), size.height - 2.dp.toPx()),
                        androidx.compose.ui.geometry.Size(
                            (size.width - 8.dp.toPx()).coerceAtLeast(0f),
                            2.dp.toPx(),
                        ),
                        androidx.compose.ui.geometry.CornerRadius(CornerRadiusDp.toPx()),
                    )
            }
            .padding(horizontal = 8.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (icon != null) Symbol(icon, tint, if (iconOnly) 22.dp else 17.dp)
        if (flag != null) rememberFlagSheet().Flag(flag, 0.dp)
        if (!iconOnly)
            TrackLabel(
                label, technologies, afterLanguage, 14.sp, tint,
                weight = if (primary) FontWeight.Bold else FontWeight.Medium,
                modifier = if (technologies.isEmpty()) Modifier else Modifier.weight(1f, fill = false),
            )
    }
}

internal object ControlMenuPosition : PopupPositionProvider {
    override fun calculatePosition(
        anchorBounds: IntRect,
        windowSize: IntSize,
        layoutDirection: LayoutDirection,
        popupContentSize: IntSize,
    ): IntOffset {
        val x =
            anchorBounds.left.coerceIn(
                0,
                (windowSize.width - popupContentSize.width).coerceAtLeast(0),
            )
        val above = anchorBounds.top - popupContentSize.height - anchorBounds.height / 2
        return IntOffset(
            x,
            if (above >= 0 && anchorBounds.top > windowSize.height / 2) above
            else
                anchorBounds.bottom.coerceAtMost(
                    (windowSize.height - popupContentSize.height).coerceAtLeast(0)
                ),
        )
    }
}

@Composable
fun ChoiceMenu(
    label: String,
    icon: Glyph?,
    values: List<Pair<Int, String>>,
    selected: Int,
    modifier: Modifier = Modifier,
    onMenuHeight: (Int) -> Unit = {},
    flags: Map<Int, String?> = emptyMap(),
    field: Boolean = false,
    menuWidth: Dp = if (field) 430.dp else 262.dp,
    allowReselect: Boolean = false,
    technologies: Map<Int, List<String>> = emptyMap(),
    languageTracks: Set<Int> = emptySet(),
    choose: (Int) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    val opener = remember { FocusRequester() }
    var restoreFocus by remember { mutableStateOf(false) }
    fun show(value: Boolean) {
        expanded = value
        restoreFocus = field && !value
    }
    LaunchedEffect(restoreFocus) {
        if (restoreFocus) {
            withFrameNanos {}
            if (values.size > 1) opener.requestFocus()
            restoreFocus = false
        }
    }
    Box(if (field) Modifier else modifier) {
        if (field)
            TrackField(
                label,
                modifier.widthIn(max = if (mobile()) 220.dp else Dp.Infinity).focusRequester(opener),
                flags[selected],
                expanded,
                if (values.size > 1) ({ show(true) }) else null,
                technologies[selected].orEmpty(),
                selected in languageTracks,
            )
        else Action(
            label, icon = icon, flag = flags[selected],
            technologies = technologies[selected].orEmpty(),
            afterLanguage = selected in languageTracks,
        ) { show(true) }
        if (expanded)
            Popup(
                popupPositionProvider = ControlMenuPosition,
                onDismissRequest = { show(false) },
                properties = PopupProperties(focusable = true),
            ) {
                DisposableEffect(Unit) { onDispose { onMenuHeight(0) } }
                val active = remember { FocusRequester() }
                LaunchedEffect(Unit) {
                    withFrameNanos {}
                    active.requestFocus()
                }
                val current = values.indexOfFirst { it.first == selected }.coerceAtLeast(0)
                val sheet = if (flags.isEmpty()) null else rememberFlagSheet()
                LazyColumn(
                    Modifier.width(menuWidth)
                        .heightIn(max = 228.dp)
                        .onSizeChanged { onMenuHeight(it.height) }
                        .clip(Corners)
                        .background(Color(0xfa101827))
                        .border(1.dp, Color.White.copy(.14f), Corners)
                        .padding(if (field) 0.dp else 5.dp),
                    state = rememberLazyListState(current),
                ) {
                    itemsIndexed(values) { index, (value, title) ->
                        var focused by remember { mutableStateOf(false) }
                        Row(
                            (if (index == current) Modifier.focusRequester(active) else Modifier)
                                .fillMaxWidth()
                                .onFocusChanged {
                                    focused = it.isFocused
                                }
                                .clip(if (field) RectangleShape else Corners)
                                .background(
                                    if (focused) Blue
                                    else if (field && value == selected) Blue.copy(.55f)
                                    else Color.Transparent
                                )
                                .clickable(interactionSource = null, indication = null) {
                                    show(false)
                                    if (allowReselect || value != selected) choose(value)
                                }
                                .padding(
                                    horizontal = if (field) 8.dp else 11.dp,
                                    vertical = if (field) 6.dp else 9.dp,
                                ),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            flags[value]?.let { sheet?.Flag(it) }
                            TrackLabel(
                                title, technologies[value].orEmpty(), value in languageTracks, 14.sp,
                                lineHeight = 18.sp, lines = 2, fill = true,
                            )
                            if (value == selected)
                                Symbol(Glyph.Check, if (focused) Color.White else Highlight, 16.dp)
                        }
                    }
                }
            }
    }
}
