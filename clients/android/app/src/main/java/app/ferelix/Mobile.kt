package app.ferelix

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.core.net.toUri

internal fun isTelevision(mode: Int) =
    mode and Configuration.UI_MODE_TYPE_MASK == Configuration.UI_MODE_TYPE_TELEVISION

internal val Context.deviceType: String
    get() = if (isTelevision(resources.configuration.uiMode)) "android_tv" else "android"

internal val Context.platformName: String
    get() = if (deviceType == "android_tv") "Android TV" else "Android"

@Composable internal fun mobile() = !isTelevision(LocalConfiguration.current.uiMode)

@Composable
internal fun windowWidthDp() =
    with(LocalDensity.current) {
        LocalWindowInfo.current.containerSize.width.toDp().value.toInt()
    }

@Composable internal fun narrow() = mobile() && windowWidthDp() < 600

// One size for TV shelves and grids, based on the indexed library.
internal const val TV_POSTER_COLUMNS = 7

internal fun columnsForWidth(width: Int, touch: Boolean) =
    if (touch) (width / 124).coerceIn(2, 8) else TV_POSTER_COLUMNS

// Shared by horizontal shelves and every portrait grid on phones. A card includes
// 3 dp of padding on each side, so the visible gutter is gap + 6 dp.
internal class PhonePosters(width: Dp) {
    companion object {
        val minArtwork = 96.dp
        val inset = 18.dp
        val gap = 4.dp
    }

    private val available = width - inset * 2
    val columns = ((available + gap) / (minArtwork + 6.dp + gap)).toInt().coerceAtLeast(2)
    val cardWidth = ((available - gap * (columns - 1)) / columns).coerceAtLeast(7.dp)

    // The alphabet takes the place of the outer margins, not part of a poster.
    fun start(indexed: Boolean) = if (indexed) inset * 2 - LibraryGridMetrics.indexWidth else inset
    fun end(indexed: Boolean) = if (indexed) 0.dp else inset
}

@Composable
internal fun phonePosters(): PhonePosters? {
    if (!mobile() || LocalConfiguration.current.smallestScreenWidthDp !in 1..599) return null
    val width = catalogueWidth()
    return remember(width) { PhonePosters(width) }
}

@Composable internal fun gridColumns() =
    phonePosters()?.columns ?: columnsForWidth(windowWidthDp(), mobile())

internal object LibraryGridMetrics {
    val gap = 12.dp
    val end = 12.dp
    val indexGap = 8.dp
    val indexWidth = 28.dp

    fun start(touch: Boolean) = if (touch) 12.dp else 32.dp

    // Match the default title grid, including its alphabetical index, regardless of sorting.
    fun cardWidth(width: Dp, touch: Boolean, columns: Int): Dp {
        val available = width - start(touch) - end - indexGap - indexWidth - gap * (columns - 1)
        return (available / columns).coerceAtLeast(7.dp)
    }
}

@Composable
private fun catalogueWidth(): Dp {
    val touch = mobile()
    val density = LocalDensity.current
    val window = LocalWindowInfo.current.containerSize.width
    val sides =
        if (touch) {
            val insets = WindowInsets.safeDrawing
            val direction = androidx.compose.ui.platform.LocalLayoutDirection.current
            insets.getLeft(density, direction) + insets.getRight(density, direction)
        } else 0
    return with(density) { (window - sides).toDp() } - LocalNavigationInset.current
}

@Composable
internal fun libraryCardWidth(): Dp {
    return phonePosters()?.cardWidth
        ?: LibraryGridMetrics.cardWidth(catalogueWidth(), mobile(), gridColumns())
}

@Composable
internal fun MobileConnect(
    address: String,
    edit: (String) -> Unit,
    hosts: Map<String, String>,
    searching: Boolean,
    connect: (String) -> Unit,
    checking: Boolean = false,
    addressError: Int? = null,
) {
    Column(
        Modifier.fillMaxSize()
            .background(Brush.verticalGradient(listOf(Color(0xff10244b), Night, Night)))
            .safeDrawingPadding()
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            Modifier.widthIn(max = 440.dp).fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Spacer(Modifier.height(20.dp))
            Logo(Modifier.size(176.dp, 56.dp))
            Text(
                tr(R.string.server),
                fontSize = 26.sp,
                fontWeight = FontWeight.Bold,
            )
            OutlinedTextField(
                address,
                edit,
                Modifier.fillMaxWidth(),
                label = { Text(tr(R.string.address)) },
                placeholder = { Text("media.example.org") },
                keyboardOptions =
                    androidx.compose.foundation.text.KeyboardOptions(
                        keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri,
                        imeAction = androidx.compose.ui.text.input.ImeAction.Go,
                    ),
                keyboardActions = androidx.compose.foundation.text.KeyboardActions(onGo = { connect(address) }),
                singleLine = true,
            )
            addressError?.let { Text(tr(it), color = Color(0xffffb3ae)) }
            CatalogueButton(
                tr(if (checking) R.string.checking_server else R.string.connect),
                Modifier.fillMaxWidth(),
                primary = true,
            ) {
                if (address.isNotBlank()) connect(address)
            }
            PrivacyButton()
            HorizontalDivider(color = Panel)
            Text(tr(R.string.nearby), color = Muted)
            if (hosts.isEmpty()) {
                if (searching) LinearProgressIndicator()
                else Text(tr(R.string.no_nearby_servers), color = Muted)
            }
            for ((name, url) in hosts) CatalogueButton(name) { connect(url) }
        }
    }
}

@Composable
internal fun PairingPanel(server: String, code: String, error: Boolean, temporary: Boolean, retry: () -> Unit) {
    val context = LocalContext.current
    var browserError by remember(code) { mutableStateOf(false) }
    fun browser() {
        val link =
            (normalizeServer(server) + "/tv")
                .toUri()
                .buildUpon()
                .appendQueryParameter("code", code)
                .build()
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW, link))
        } catch (_: android.content.ActivityNotFoundException) {
            browserError = true
        }
    }
    Column(
        Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(tr(R.string.pair), fontSize = 22.sp, fontWeight = FontWeight.Bold)
        if (code.isNotEmpty()) {
            val url = normalizeServer(server) + "/tv"
            Image(remember(url, code) { qr("$url?code=$code") }, null, Modifier.size(172.dp))
            Text(code.chunked(4).joinToString(" "), fontSize = 26.sp, letterSpacing = 2.sp)
            Text(tr(if (temporary && !mobile()) R.string.finish_on_web else R.string.pair_help), color = Muted)
            Text(url)
            Text(tr(R.string.expiry), color = Muted)
            if (mobile()) CatalogueButton(tr(R.string.open_browser)) { browser() }
        } else if (!error) CircularProgressIndicator()
        if (error || browserError) Text(tr(R.string.error), color = Color(0xffffb3ae))
        if (error) CatalogueButton(tr(R.string.retry), onClick = retry)
    }
}

internal fun libraryRoute(library: Obj): String {
    val kind = if (library.str("library_type") == "movie") "movie" else "series"
    return "library/${library.int("id")}/$kind"
}

@Composable
internal fun CatalogueLayout(
    active: String,
    go: (String) -> Unit,
    arrivals: Int = 0,
    content: @Composable ColumnScope.() -> Unit,
) {
    if (!mobile()) {
        Column(Modifier.fillMaxSize(), content = content)
        return
    }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).fillMaxWidth(), content = content)
        HorizontalDivider(color = Panel)
        Row(Modifier.fillMaxWidth().height(64.dp)) {
            @Composable
            fun Tab(route: String, label: Int, icon: Glyph) {
                val selected = active.substringBefore('/') == route
                val color = if (selected) Highlight else Muted
                Column(
                    Modifier.weight(1f).fillMaxHeight().selectable(
                        selected = selected,
                        role = androidx.compose.ui.semantics.Role.Tab,
                    ) {
                        go(route)
                    },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically),
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Symbol(icon, color, 22.dp)
                        if (route == "watchlist")
                            ArrivalBadge(arrivals, Modifier.align(Alignment.TopEnd).offset(11.dp, (-5).dp))
                    }
                    Text(
                        tr(label),
                        fontSize = 11.sp,
                        color = color,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            Tab("home", R.string.home, Glyph.Home)
            Tab("library", R.string.library, Glyph.Library)
            Tab("watchlist", R.string.watchlist, Glyph.Bookmark)
            Tab("search", R.string.search, Glyph.Search)
        }
    }
}

@Composable
internal fun Modifier.touchScroll(): Modifier {
    if (!mobile()) return this
    val state = rememberScrollState()
    return horizontalScroll(state, enabled = false).panRow(state)
}

internal fun tapSeek(x: Float, width: Int) = if (x < width / 2f) -10_000L else 10_000L
