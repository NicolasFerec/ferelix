package com.ferelix.tv

import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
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

val Blue = Color(0xff0761ee)
val Night = Color(0xff0b0e14)
val Panel = Color(0xff1a2231)
val Muted = Color(0xffaeb9ca)
val Corners = RoundedCornerShape(6.dp)

@Composable fun tr(id: Int) = stringResource(id)

class MainActivity : ComponentActivity() {
    @OptIn(ExperimentalFoundationApi::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(
                colorScheme =
                    darkColorScheme(
                        primary = Blue,
                        background = Night,
                        surface = Panel,
                        onSurface = Color.White,
                    )
            ) {
                Surface(Modifier.fillMaxSize(), color = Night, contentColor = Color.White) {
                    var api by remember { mutableStateOf<Api?>(null) }
                    var loaded by remember { mutableStateOf(false) }
                    LaunchedEffect(Unit) {
                        api = Api.restore(applicationContext)
                        api?.let { restored ->
                            val auth = launch {
                                try {
                                    restored.ensureAccess()
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (_: Exception) {
                                    /* Home will offer a retry. */
                                }
                            }
                            withTimeoutOrNull(1200) { auth.join() }
                        }
                        loaded = true
                    }
                    val current = api
                    when {
                        !loaded ->
                            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                                Logo(Modifier.size(320.dp, 102.dp))
                            }
                        current == null || current.expired -> Connect { api = it }
                        else ->
                            CompositionLocalProvider(LocalBringIntoViewSpec provides RemoteScroll) {
                                Catalogue(current) { api = null }
                            }
                    }
                }
            }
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
fun Connect(connected: (Api) -> Unit) {
    val context = LocalContext.current.applicationContext
    val hosts = remember { mutableStateMapOf<String, String>() }
    var searching by remember { mutableStateOf(true) }
    LaunchedEffect(Unit) {
        delay(6000)
        searching = false
    }
    var address by rememberSaveable { mutableStateOf("") }
    var server by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var error by remember { mutableStateOf(false) }
    LaunchedEffect(server) {
        code = ""
        if (server.isEmpty()) {
            hosts.clear()
            discover(context).collect { (name, url) ->
                if (url.isEmpty()) hosts.remove(name) else hosts[name] = url
            }
        } else
            try {
                val api = Api(context, normalizeServer(server))
                val ticket =
                    api.publicPost(
                            "auth/tv/start",
                            json("name" to Build.MODEL.take(64).ifBlank { "Android TV" }),
                        )
                        .jsonObject
                code = ticket.str("code")
                while (isActive) {
                    delay(2100)
                    val response = api.publicPost("auth/tv/poll", ticket)
                    if (response is Obj) {
                        api.accept(response)
                        connected(api)
                        break
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = true
                server = ""
            }
    }
    BackHandler(server.isNotEmpty()) { server = "" }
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
                if (server.isEmpty()) {
                    OutlinedTextField(
                        address,
                        { address = it },
                        label = { Text(tr(R.string.address)) },
                        placeholder = { Text("http://192.168.1.10:8659") },
                        shape = Corners,
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth().initialFocus().remoteInput(),
                    )
                    if (error) Text(tr(R.string.error), color = Color(0xffffb3ae))
                    CatalogueButton(tr(R.string.connect), primary = true) {
                        if (address.isNotBlank()) {
                            error = false
                            server = address
                        }
                    }
                } else {
                    if (code.isNotEmpty()) {
                        Text(tr(R.string.pair_help), color = Muted)
                        Text(normalizeServer(server) + "/tv")
                        Text(
                            code.chunked(4).joinToString(" "),
                            fontSize = 38.sp,
                            letterSpacing = 3.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(tr(R.string.expiry), color = Muted)
                    }
                    CatalogueButton(tr(R.string.cancel), Modifier.initialFocus()) { server = "" }
                }
            }
            Box(Modifier.width(310.dp), contentAlignment = Alignment.Center) {
                when {
                    server.isEmpty() ->
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            item { Text(tr(R.string.nearby), color = Muted) }
                            if (hosts.isEmpty())
                                item {
                                    if (searching) LinearProgressIndicator()
                                    else Text(tr(R.string.manual), color = Muted)
                                }
                            items(hosts.keys.toList()) { name ->
                                CatalogueButton(name) {
                                    address = hosts[name].orEmpty()
                                    server = address
                                    error = false
                                }
                            }
                        }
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
fun Catalogue(api: Api, logout: () -> Unit) {
    val nav = rememberNavController()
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
    val account =
        AccountMenu(
            username = user?.str("username").orEmpty(),
            avatar = user?.let { api.image(it.str("profile_image_url")) },
            settings = { settingsOpen = true },
            profile = { nav.navigate("profile") { launchSingleTop = true } },
            logout = {
                if (!signingOut) {
                    signingOut = true
                    scope.launch {
                        if (api.logout()) logout()
                        else {
                            signingOut = false
                            android.widget.Toast.makeText(
                                    api.context,
                                    R.string.error,
                                    android.widget.Toast.LENGTH_LONG,
                                )
                                .show()
                        }
                    }
                }
            },
        )
    if (settingsOpen) Settings(prefs) { settingsOpen = false }
    val open: (Obj) -> Unit = { card ->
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
    @Composable
    fun Page(
        entry: androidx.navigation.NavBackStackEntry,
        route: String,
        body: @Composable (List<Obj>) -> Unit,
    ) {
        val home = remember(entry) { nav.getBackStackEntry("home") }
        val model: HomeModel = androidx.lifecycle.viewmodel.compose.viewModel(home)
        val state by model.state.collectAsState()
        Column(Modifier.fillMaxSize()) {
            CatalogueHeader(
                state.libraries,
                account,
                route.ifEmpty { entry.savedStateHandle.get<String>("origin").orEmpty() },
                initial = if (route == "watchlist") route else "",
            ) {
                if (it != route) go(it)
            }
            SelectablePage(api) { body(state.libraries) }
        }
    }
    NavHost(nav, startDestination = "home") {
        composable("profile") { entry ->
            Page(entry, "profile") {
                ReaderProfile(api, account.username, open) { nav.navigate("favorites") }
            }
        }
        composable("favorites") { entry ->
            Page(entry, "favorites") { FavoriteEditor(api) { nav.popBackStack() } }
        }
        composable("home") { SelectablePage(api) { Home(api, account, go, open) } }
        composable("library/{id}/{kind}") { entry ->
            val library = entry.arguments?.getString("id")
            val kind = entry.arguments?.getString("kind")
            Page(entry, "library/$library/$kind") { libraries ->
                val name = libraries.firstOrNull { it.str("id") == library }?.str("name").orEmpty()
                val row =
                    remember(entry) {
                        entry.savedStateHandle.get<String>("shelf")?.let {
                            kotlinx.serialization.json.Json.parseToJsonElement(it) as Obj
                        }
                    }
                Library(api, requireNotNull(library), requireNotNull(kind), name, open, row)
            }
        }
        composable("search") { entry -> Page(entry, "search") { SearchGrid(api, open) } }
        composable("watchlist") { entry -> Page(entry, "watchlist") { Watchlist(api, open) } }
        fun playRoute(item: Int, file: Int, at: Long, audio: Int, subtitle: Int, from: Int = 0) =
            "play/$item/$file/$at/$audio/$subtitle/$from"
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
                next = { item, file, pos ->
                    nav.navigate(playRoute(item, file, pos, -2, -2, arg("item").toInt())) {
                        popUpTo(entry.destination.id) { inclusive = true }
                    }
                },
            )
        }
    }
}
