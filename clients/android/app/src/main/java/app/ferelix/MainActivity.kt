package app.ferelix

import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.navigation.compose.*
import com.google.zxing.BarcodeFormat
import com.google.zxing.MultiFormatWriter
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

val Corners = RoundedCornerShape(CornerRadiusDp)
internal val FerelixShapes = Shapes(
    extraSmall = Corners,
    small = Corners,
    medium = Corners,
    large = Corners,
    extraLarge = Corners,
)

@Composable fun tr(id: Int) = stringResource(id)

class MainActivity : ComponentActivity() {
    @OptIn(ExperimentalFoundationApi::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!isTelevision(resources.configuration.uiMode)) {
            val bars = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
            enableEdgeToEdge(statusBarStyle = bars, navigationBarStyle = bars)
        }
        setContent {
            FerelixTheme { Accounts(applicationContext) }
        }
    }
}

@Composable
internal fun FerelixTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        shapes = FerelixShapes,
        colorScheme =
            darkColorScheme(
                primary = Blue,
                background = Night,
                surface = Panel,
                onSurface = Color.White,
            )
    ) {
        Surface(Modifier.fillMaxSize(), color = Night, contentColor = Color.White) {
            content()
        }
    }
}

@Composable
fun Busy() =
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }

@Composable
fun Logo(modifier: Modifier = Modifier.size(116.dp, 37.dp)) {
    Image(painterResource(R.drawable.wordmark), "Ferelix", modifier)
}

@Composable
fun Modifier.initialFocus(key: Any = Unit): Modifier {
    if (mobile()) return this
    val requester = remember { FocusRequester() }
    LaunchedEffect(key) {
        withFrameNanos {}
        requester.requestFocus()
    }
    return focusRequester(requester)
}

@Composable
fun Failure(retry: () -> Unit) {
    Column(
        Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(tr(R.string.error), color = Muted)
        Spacer(Modifier.height(18.dp))
        Action(tr(R.string.retry), Modifier.initialFocus(), click = retry)
    }
}

internal fun qr(value: String): ImageBitmap {
    val matrix = MultiFormatWriter().encode(value, BarcodeFormat.QR_CODE, 420, 420)
    val pixels =
        IntArray(420 * 420) {
            if (matrix[it % 420, it / 420]) android.graphics.Color.BLACK
            else android.graphics.Color.WHITE
        }
    return Bitmap.createBitmap(pixels, 420, 420, Bitmap.Config.ARGB_8888).asImageBitmap()
}

@Composable
fun Modifier.remoteInput(): Modifier {
    val manager = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    return onPreviewKeyEvent {
        val e = it.nativeKeyEvent
        val direction =
            when (e.keyCode) {
                KeyEvent.KEYCODE_DPAD_DOWN -> FocusDirection.Down
                KeyEvent.KEYCODE_DPAD_UP -> FocusDirection.Up
                else -> return@onPreviewKeyEvent false
            }
        if (e.action == KeyEvent.ACTION_DOWN) {
            keyboard?.hide()
            manager.moveFocus(direction)
        } else true
    }
}

@Composable
fun Connect(fixed: String? = null, cancel: () -> Unit = {}, connected: (Api) -> Unit) {
    val context = LocalContext.current.applicationContext
    val hosts = remember { mutableStateMapOf<String, String>() }
    var searching by remember { mutableStateOf(true) }

    var address by rememberSaveable { mutableStateOf("") }
    var server by remember { mutableStateOf(fixed.orEmpty()) }
    val phone = mobile()
    var manual by remember { mutableStateOf(false) }
    var temporary by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    var passwordMode by remember { mutableStateOf(phone && fixed != null) }
    var code by remember { mutableStateOf("") }
    var error by remember { mutableStateOf(false) }
    val keyboard = LocalSoftwareKeyboardController.current
    var pending by remember { mutableStateOf<String?>(null) }
    var addressError by remember { mutableStateOf<Int?>(null) }

    fun edit(value: String) {
        pending = null
        addressError = null
        address = value
    }

    fun checkServer(value: String) {
        if (pending != null || value.isBlank()) return
        keyboard?.hide()
        edit(value)
        try {
            pending = normalizeServer(value)
        } catch (_: IllegalArgumentException) {
            addressError = R.string.invalid_server
        }
    }

    LaunchedEffect(pending) {
        val target = pending ?: return@LaunchedEffect
        val failure =
            try {
                if (Api(context, target).setupComplete()) null else R.string.server_not_ready
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                R.string.server_unreachable
            }
        if (pending != target) return@LaunchedEffect
        pending = null
        addressError = failure
        if (failure == null) {
            server = target
            passwordMode = phone
        }
    }

    fun back() {
        pending = null
        addressError = null
        code = ""
        error = false
        temporary = false
        when {
            // Password is the first choice on phones, QR pairing on TV.
            passwordMode != phone -> passwordMode = phone
            fixed != null -> cancel()
            server.isNotEmpty() -> {
                passwordMode = false
                server = ""
            }
            else -> manual = false
        }
    }
    BackHandler(server.isNotEmpty() || manual || pending != null) {
        if (pending != null) pending = null else back()
    }
    if (passwordMode) {
        PasswordLogin(
            server,
            ::back,
            connected,
            onTemporary = {
                temporary = true
                passwordMode = false
            },
            browser = if (phone) ({ passwordMode = false }) else null,
        )
        return
    }
    LaunchedEffect(server, attempt) {
        code = ""
        if (server.isNotEmpty()) error = false
        searching = true
        if (server.isEmpty()) {
            launch {
                delay(6000)
                searching = false
            }
            hosts.clear()
            discover(context).collect { (name, url) ->
                if (url.isEmpty()) hosts.remove(name) else hosts[name] = url
            }
        } else
            try {
                val api = Api(context, normalizeServer(server))
                val ticket =
                    api.publicPost(
                            "auth/pairing/start",
                            json(
                                "name" to Build.MODEL.take(64).ifBlank { context.platformName },
                                "device_id" to installationId(context),
                                "device_type" to context.deviceType,
                            ),
                        )
                        .jsonObject
                code = ticket.str("code")
                try {
                    while (isActive) {
                        delay(2100)
                        val response = api.publicPost("auth/pairing/poll", ticket)
                        if (response is Obj) {
                            api.accept(response)
                            connected(api)
                            return@LaunchedEffect
                        }
                    }
                } finally {
                    if (!isActive) {
                        // Retire the displayed code when changing methods or leaving this screen.
                        withContext(NonCancellable) {
                            runCatching {
                                withTimeout(3000) { api.publicPost("auth/pairing/cancel", ticket) }
                            }
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                code = ""
                error = true
                if (fixed == null && runCatching { normalizeServer(server) }.isFailure) server = ""
            }
    }
    if (phone) {
        MobileConnect(
            address,
            ::edit,
            hosts,
            searching,
            server,
            code,
            error,
            temporary,
            retry = { attempt++ },
            connect = ::checkServer,
            checking = pending != null,
            addressError = addressError,
            back = ::back,
        )
        return
    }
    Column(
        Modifier.fillMaxSize()
            .background(Brush.linearGradient(listOf(Color(0xff10244b), Night, Night)))
            .padding(horizontal = 60.dp, vertical = 42.dp)
    ) {
        Logo(Modifier.size(232.dp, 74.dp))
        Row(
            Modifier.fillMaxWidth().weight(1f),
            horizontalArrangement = Arrangement.spacedBy(50.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text(
                    tr(if (server.isEmpty()) R.string.server else R.string.pair),
                    fontSize = 30.sp,
                    fontWeight = FontWeight.Bold,
                )
                if (server.isEmpty() && !manual) {
                    Text(tr(R.string.nearby), color = Muted)
                    if (searching) LinearProgressIndicator()
                    else if (hosts.isEmpty()) Text(tr(R.string.no_servers), color = Muted)
                    LazyColumn(
                        Modifier.weight(1f, fill = false).heightIn(max = 180.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        itemsIndexed(hosts.keys.toList(), key = { _, name -> name }) { index, name
                            ->
                            CatalogueButton(
                                name,
                                if (index == 0) Modifier.initialFocus() else Modifier,
                                primary = true,
                            ) {
                                checkServer(hosts[name].orEmpty())
                            }
                        }
                    }
                    CatalogueButton(
                        tr(R.string.manual),
                        if (hosts.isEmpty()) Modifier.initialFocus() else Modifier,
                    ) {
                        edit(address)
                        manual = true
                        error = false
                    }
                    if (pending != null) Text(tr(R.string.checking_server), color = Muted)
                    addressError?.let { Text(tr(it), color = Color(0xffffb3ae)) }
                    PrivacyButton()
                } else if (server.isEmpty()) {
                    OutlinedTextField(
                        address,
                        ::edit,
                        label = { Text(tr(R.string.address)) },
                        placeholder = { Text("media.example.org") },
                        shape = Corners,
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth().initialFocus().remoteInput(),
                    )
                    addressError?.let { Text(tr(it), color = Color(0xffffb3ae)) }
                    CatalogueButton(
                        tr(if (pending != null) R.string.checking_server else R.string.connect),
                        primary = true,
                    ) {
                        checkServer(address)
                    }
                } else {
                    if (code.isNotEmpty()) {
                        Text(
                            tr(if (temporary) R.string.finish_on_web else R.string.pair_help),
                            color = Muted,
                        )
                        Text(normalizeServer(server) + "/tv")
                        Text(
                            code.chunked(4).joinToString(" "),
                            fontSize = 38.sp,
                            letterSpacing = 3.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(tr(R.string.expiry), color = Muted)
                    }
                    if (error) {
                        Text(tr(R.string.error), color = Muted)
                    }
                    Text(tr(R.string.shared_warning), color = Muted, fontSize = 13.sp)
                    if (error) CatalogueButton(tr(R.string.retry)) { attempt++ }
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        CatalogueButton(tr(R.string.password), Modifier.initialFocus()) {
                            passwordMode = true
                        }
                        CatalogueButton(tr(R.string.cancel)) { back() }
                    }
                }
            }
            Box(Modifier.width(310.dp), contentAlignment = Alignment.Center) {
                when {
                    server.isEmpty() || error -> Unit
                    code.isEmpty() -> CircularProgressIndicator()
                    else ->
                        Image(
                            remember(code) { qr(normalizeServer(server) + "/tv?code=" + code) },
                            null,
                            Modifier.size(205.dp).clip(Corners),
                        )
                }
            }
        }
    }
}

@Composable
fun Catalogue(api: Api, switchAccount: () -> Unit, logout: () -> Unit) {
    CatalogueHost(api, rememberNavController(), switchAccount, logout)
}

@Composable
internal fun CatalogueHost(
    api: Api,
    nav: androidx.navigation.NavHostController,
    switchAccount: () -> Unit,
    logout: () -> Unit,
) {
    val prefs = remember { Options(api.context) }
    val scope = rememberCoroutineScope()
    val user by
        produceState<Obj?>(null, api) {
            try {
                value = api.get("users/me/identity")
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Keep the account menu available if the profile cannot be loaded.
            }
        }
    var settingsOpen by remember { mutableStateOf(false) }
    var signingOut by remember { mutableStateOf(false) }
    var devices by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf(false) }
    val entry by nav.currentBackStackEntryAsState()
    val playing = entry?.destination?.route?.startsWith("play/") == true
    val account =
        AccountMenu(
            arrivals = arrivalCount(api, playing),
            username = user?.str("username").orEmpty(),
            avatar = user?.let { api.image(it.str("profile_image_url")) },
            settings = { settingsOpen = true },
            profile = { nav.navigate("profile") { launchSingleTop = true } },
            switchAccount = switchAccount,
            devices = { devices = true },
            logout = { confirm = true },
        )
    if (devices) Devices(api, { devices = false }, logout)
    if (confirm)
        RemoveDialog(user?.str("username").orEmpty(), false, { confirm = false }) {
            if (!signingOut) {
                signingOut = true
                scope.launch {
                    if (api.logout()) logout()
                    else {
                        signingOut = false
                        confirm = false
                        android.widget.Toast.makeText(
                                api.context,
                                R.string.error,
                                android.widget.Toast.LENGTH_LONG,
                            )
                            .show()
                    }
                }
            }
        }
    if (settingsOpen) Settings(api, prefs) { settingsOpen = false }
    val open: (Obj) -> Unit = { card ->
        card.arrivalReceipt()?.let { path ->
            // The originating shelf leaves composition during navigation.
            scope.launch {
                try {
                    api.call(path, json(), "PUT")
                    api.watchlistRevision++
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    // Do not clear the badge without confirmation.
                }
            }
        }
        val source = nav.currentBackStackEntry
        val origin =
            when (source?.destination?.route) {
                "library/{id}/{kind}" ->
                    "library/${source.arguments?.getString("id")}/${source.arguments?.getString("kind")}"
                "person/{id}",
                "remote/{kind}/{id}",
                "episode/{id}/{number}",
                "item/{id}",
                "file/{id}" -> source.savedStateHandle.get<String>("origin")
                else -> source?.destination?.route
            }
        if (card.str("kind") == "shelf") {
            val library = card.int("library_id")
            val kind = source?.arguments?.getString("kind") ?: card.str("library_kind")
            nav.navigate("library/$library/$kind")
            nav.currentBackStackEntry?.savedStateHandle?.set("shelf", card.toString())
        } else {
            nav.navigate(card.destination())
            nav.currentBackStackEntry
                ?.savedStateHandle
                ?.set("previewKind", card.str("kind").ifBlank { card.str("item_kind") })
        }
        card.int("selected_season")?.let {
            nav.currentBackStackEntry?.savedStateHandle?.set("season", it)
        }
        nav.currentBackStackEntry?.savedStateHandle?.set("origin", origin)
    }
    val go: (String) -> Unit = { route ->
        nav.navigate(route) {
            popUpTo("home")
            launchSingleTop = true
        }
    }
    fun playRoute(item: Int, file: Int, at: Long, audio: Int, subtitle: Int, from: Int = 0) =
        "play/$item/$file/$at/$audio/$subtitle/$from"
    val playTrailer: (Int) -> Unit = { file -> nav.navigate(playRoute(0, file, 0, -2, -2)) }

    @Composable
    fun SectionPage(
        entry: androidx.navigation.NavBackStackEntry,
        route: String,
        body: @Composable HomeModel.(HomeState, SectionHeader) -> Unit,
    ) {
        val home = remember(entry) { nav.getBackStackEntry("home") }
        val model: HomeModel = androidx.lifecycle.viewmodel.compose.viewModel(home)
        val state by model.state.collectAsState()
        val active = route.ifEmpty { entry.savedStateHandle.get<String>("origin").orEmpty() }
        CatalogueFrame(active, state.libraries, account, go) {
            SelectablePage(api, playTrailer) {
                Column(Modifier.fillMaxSize()) {
                    model.body(state) { tools ->
                        CatalogueHeader(state.libraries, account, active, tools = tools) {
                            if (it != route) go(it)
                        }
                    }
                }
            }
        }
    }

    @Composable
    fun Page(
        entry: androidx.navigation.NavBackStackEntry,
        route: String,
        body: @Composable HomeModel.(HomeState) -> Unit,
    ) {
        SectionPage(entry, route) { state, header ->
            header(null)
            body(state)
        }
    }
    val fullscreen = mobile() && playing
    if (fullscreen) ImmersivePlayback()
    NavHost(
        nav,
        startDestination = "home",
        modifier = if (mobile() && !fullscreen) Modifier.safeDrawingPadding() else Modifier,
    ) {
        composable("profile") { entry ->
            Page(entry, "profile") {
                ReaderProfile(api, account.username, open, { devices = true }) {
                    nav.navigate("favorites")
                }
            }
        }
        composable("favorites") { entry ->
            Page(entry, "favorites") { FavoriteEditor(api) { nav.popBackStack() } }
        }
        composable("home") { SelectablePage(api, playTrailer) { Home(api, account, go, open) } }
        composable("library") { entry ->
            Page(entry, "library") { state ->
                LibraryDirectory(api, state, refresh = { refreshHeader(api) }) { route ->
                    nav.navigate(route) { launchSingleTop = true }
                }
            }
        }
        composable("library/{id}/{kind}") { entry ->
            val library = entry.arguments?.getString("id")
            val kind = entry.arguments?.getString("kind")
            SectionPage(entry, "library/$library/$kind") { _, header ->
                val row =
                    remember(entry) {
                        entry.savedStateHandle.get<String>("shelf")?.let {
                            kotlinx.serialization.json.Json.parseToJsonElement(it) as Obj
                        }
                    }
                Library(api, requireNotNull(library), requireNotNull(kind), open, row, header)
            }
        }
        composable("search") { entry -> Page(entry, "search") { SearchGrid(api, open) } }
        composable("watchlist") { entry -> SectionPage(entry, "watchlist") { _, header -> Watchlist(api, open, header) } }
        composable("person/{id}") { entry ->
            Page(entry, "") { PersonPage(api, entry.arguments!!.getString("id")!!.toInt(), open) }
        }
        for (route in
            listOf(
                "item/{id}",
                "file/{id}",
                "remote/{kind}/{id}",
                "episode/{id}/{number}",
            )) composable(route) { entry ->
            val type = route.substringBefore('/')
            val id = entry.arguments!!.getString("id")!!.toInt()
            Page(entry, "") {
                Detail(
                    api,
                    id,
                    type == "file",
                    open,
                    { nav.popBackStack() },
                    entry.savedStateHandle.get<Int>("season"),
                    entry.arguments?.getString("kind"),
                    entry.arguments?.getString("number")?.toInt(),
                    entry.savedStateHandle.get<String>("previewKind"),
                ) { item, file, pos, audio, sub ->
                    nav.navigate(playRoute(item, file, pos, audio, sub))
                }
            }
        }
        composable("play/{item}/{file}/{at}/{audio}/{sub}/{from}") { entry ->
            fun arg(name: String) = entry.arguments!!.getString(name)!!.toLong()
            PlayerScreen(
                api,
                prefs,
                arg("item").toInt(),
                arg("file").toInt(),
                arg("at"),
                arg("audio").toInt(),
                arg("sub").toInt(),
                arg("from").toInt(),
                exit = { nav.popBackStack() },
                next = { item, file, pos, source ->
                    nav.navigate(playRoute(item, file, pos, -2, -2, source)) {
                        popUpTo(entry.destination.id) { inclusive = true }
                    }
                },
            )
        }
    }
}
