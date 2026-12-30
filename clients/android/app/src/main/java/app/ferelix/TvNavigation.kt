package app.ferelix

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.*
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*

private val RailWidth = 60.dp
private val OpenWidth = 224.dp

@Composable
private fun RailLogo(progress: Float) {
    // Wordmark viewport 295 × 94. Below the top stroke the e starts slightly
    // left of the tip of the F. Reveal both parts without trimming that tip.
    Box(Modifier.fillMaxWidth().height(48.dp).clipToBounds()
        .wrapContentWidth(Alignment.Start, unbounded = true), contentAlignment = Alignment.CenterStart) {
        Logo(Modifier.padding(start = 11.dp).size(132.dp, 42.dp).drawWithContent {
            val edge = size.width * (68f + 227f * progress) / 295f
            val top = size.height * 32f / 94f
            val tip = maxOf(edge, size.width * 72f / 295f)
            val mask = Path().apply {
                moveTo(0f, 0f)
                lineTo(tip, 0f)
                lineTo(tip, top)
                lineTo(edge, top)
                lineTo(edge, size.height)
                lineTo(0f, size.height)
                close()
            }
            clipPath(mask) { this@drawWithContent.drawContent() }
        })
    }
}
internal val LocalNavigationInset = staticCompositionLocalOf { 0.dp }

internal fun Obj.libraryGlyph() = when (str("icon")) {
    "movie" -> Glyph.Trailer
    "tv_show" -> Glyph.TV
    "star" -> Glyph.Star
    "music" -> Glyph.Music
    "users" -> Glyph.Family
    "folder" -> Glyph.Folder
    "globe" -> Glyph.Globe
    "heart" -> Glyph.Heart
    else -> if (str("library_type") == "movie") Glyph.Trailer else Glyph.TV
}

private data class Destination(val route: String, val name: String, val icon: Glyph)

@Composable
internal fun CatalogueFrame(
    active: String,
    libraries: List<Obj>,
    account: AccountMenu,
    go: (String) -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    if (mobile()) {
        CatalogueLayout(active, go, account.arrivals, content)
        return
    }
    val entries = listOf(
        Destination("home", tr(R.string.home), Glyph.Home),
        Destination("search", tr(R.string.search), Glyph.Search),
        Destination("watchlist", tr(R.string.watchlist), Glyph.Bookmark),
    ) + libraries.map { Destination(libraryRoute(it), it.str("name"), it.libraryGlyph()) }
    val current = entries.firstOrNull { it.route == active } ?: entries.first()
    val page = remember { FocusRequester() }
    val selected = remember { FocusRequester() }
    var expanded by remember { mutableStateOf(false) }
    val progress by animateFloatAsState(if (expanded) 1f else 0f, tween(210))
    val width = RailWidth + (OpenWidth - RailWidth) * progress
    Box(Modifier.fillMaxSize()) {
        CompositionLocalProvider(LocalNavigationInset provides RailWidth) {
            Column(
                Modifier.fillMaxSize().padding(start = RailWidth)
                    .focusRequester(page).focusRestorer().focusGroup(),
                content = content,
            )
        }
        // Only the overlay grows. Keep the grid and the preview at their original coordinates.
        if (progress > 0f) Spacer(Modifier.matchParentSize().background(Color.Black.copy(.42f * progress)))
        Column(
            Modifier.width(width).fillMaxHeight().clipToBounds().background(Panel)
                .onFocusChanged { expanded = it.hasFocus }
                .focusProperties {
                    onEnter = { if (requestedFocusDirection == FocusDirection.Left) selected.requestFocus() }
                }
                .onPreviewKeyEvent {
                    it.type == KeyEventType.KeyDown && it.key == Key.DirectionRight && page.requestFocus()
                }
                .focusGroup().padding(vertical = 12.dp),
        ) {
            RailLogo(progress)
            Spacer(Modifier.height(14.dp))
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 8.dp),
                verticalArrangement = Arrangement.spacedBy(5.dp)) {
                for ((index, entry) in entries.withIndex()) key(entry.route) {
                    if (index == 3)
                        HorizontalDivider(Modifier.padding(vertical = 8.dp), color = Color.White.copy(.12f))
                    var focused by remember { mutableStateOf(false) }
                    val isCurrent = current == entry
                    val tint = when {
                        focused -> Color.White
                        isCurrent -> Highlight
                        else -> Muted
                    }
                    val background = when {
                        focused -> Blue
                        isCurrent -> Highlight.copy(.13f)
                        else -> Color.Transparent
                    }
                    Row(
                        Modifier.fillMaxWidth().height(44.dp)
                            .then(if (isCurrent) Modifier.focusRequester(selected) else Modifier)
                            .onFocusChanged { focused = it.isFocused }
                            .background(background, Corners)
                            .selectable(selected = isCurrent, role = Role.Tab) {
                                if (active == entry.route) page.requestFocus()
                                go(entry.route)
                            },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(Modifier.size(44.dp).semantics {
                            if (progress == 0f) contentDescription = entry.name
                        }, contentAlignment = Alignment.Center) {
                            Symbol(entry.icon, tint, 22.dp)
                            if (entry.route == "watchlist")
                                ArrivalBadge(account.arrivals, Modifier.align(Alignment.TopEnd))
                        }
                        if (progress > 0f) Text(
                            entry.name,
                            Modifier.wrapContentWidth(Alignment.Start, unbounded = true).width(OpenWidth - 68.dp),
                            color = tint.copy(alpha = progress),
                            fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                            maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(
                Modifier.fillMaxWidth().clipToBounds().wrapContentWidth(Alignment.Start, unbounded = true).width(OpenWidth).padding(horizontal = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                AccountButton(account, openAbove = true)
                if (progress > 0f) Text(
                    account.username, Modifier.padding(start = 10.dp),
                    color = Color.White.copy(alpha = progress), fontSize = 15.sp,
                    fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
        }
        BackHandler(expanded) { page.requestFocus() }
    }
}
