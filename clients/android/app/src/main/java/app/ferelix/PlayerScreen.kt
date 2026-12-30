@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.view.KeyEvent
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.key.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.*
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.media3.common.*
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.extractor.DefaultExtractorsFactory
import androidx.media3.session.MediaSession
import androidx.media3.ui.PlayerView
import io.github.peerless2012.ass.media.AssHandler
import io.github.peerless2012.ass.media.kt.withAssMkvSupport
import io.github.peerless2012.ass.media.kt.withAssSupport
import io.github.peerless2012.ass.media.parser.AssSubtitleParserFactory
import io.github.peerless2012.ass.media.type.AssRenderType
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

fun clock(ms: Long): String {
    val sec = ms / 1000
    return if (sec >= 3600) "%d:%02d:%02d".format(sec / 3600, sec / 60 % 60, sec % 60)
    else "%d:%02d".format(sec / 60, sec % 60)
}

@Composable
internal fun ImmersivePlayback() {
    val window = LocalActivity.current?.window ?: return
    DisposableEffect(window) {
        val decor = window.decorView
        val controller = WindowCompat.getInsetsController(window, decor)
        val behavior = controller.systemBarsBehavior
        val insets = ViewCompat.getRootWindowInsets(decor)
        val status = WindowInsetsCompat.Type.statusBars()
        val navigation = WindowInsetsCompat.Type.navigationBars()
        controller.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller.hide(status or navigation)
        onDispose {
            controller.systemBarsBehavior = behavior
            if (insets?.isVisible(status) == true) controller.show(status)
            if (insets?.isVisible(navigation) != false) controller.show(navigation)
        }
    }
}

internal fun createPlayback(
    api: Api,
    prefs: Options,
    item: Int,
    file: Int,
    at: Long,
    audio: Int,
    sub: Int,
    from: Int,
    preparing: Boolean = false,
    bitrate: Double = 0.0,
): Playback {
    val (buffer, diskRewind) = playbackBuffer(api.context, bitrate)
    val control = StartupControl(buffer, preparing)
    val upstream = OkHttpDataSource.Factory(api.http.forPlayback())
    val rewind = if (diskRewind) RewindCache(api.context, upstream) else null
    val ass = AssHandler(AssRenderType.CUES)
    val loads = PlaybackLoadPolicy()
    val context = api.context
    val player = run {
        val subtitles = AssSubtitleParserFactory(ass)
        val sources =
            DefaultMediaSourceFactory(
                    rewind ?: upstream,
                    DefaultExtractorsFactory().withAssMkvSupport(subtitles, ass),
                )
                .setSubtitleParserFactory(subtitles)
                .setLoadErrorHandlingPolicy(loads)
        ExoPlayer.Builder(context)
            .setLoadControl(control)
            .setAudioAttributes(AudioAttributes.DEFAULT, true)
            .setHandleAudioBecomingNoisy(true)
            .setVideoChangeFrameRateStrategy(
                if (prefs.enabled("frame")) C.VIDEO_CHANGE_FRAME_RATE_STRATEGY_ONLY_IF_SEAMLESS
                else C.VIDEO_CHANGE_FRAME_RATE_STRATEGY_OFF
            )
            .setMediaSourceFactory(sources)
            .setRenderersFactory(TvRenderers(context, prefs).withAssSupport(ass))
            .build()
            .also { ass.init(it) }
    }
    return Playback(api, player, ass, prefs, item, file, at, audio, sub, from, loads, control, rewind)
}

@Composable
fun PlayerScreen(
    api: Api,
    prefs: Options,
    item: Int,
    file: Int,
    at: Long,
    audio: Int,
    sub: Int,
    from: Int,
    exit: () -> Unit,
    next: (Int, Int, Long, Int) -> Unit,
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val session = remember {
        val warm = api.warm
        if (from == 0 && warm != null && warm.matches(item, file, at, audio, sub)) {
            api.warm = null
            warm.claimed = true
            warm.playback
        } else createPlayback(api, prefs, item, file, at, audio, sub, from)
    }
    val player = session.player
    val media = session.file
    val detailId = item.takeIf { it > 0 } ?: media?.int("item_id")
    val detail by
        produceState<Obj?>(null, detailId) {
            if (detailId != null) {
                try {
                    val entry = api.get("items/$detailId")
                    value = entry
                    // Older servers only include series_preview in Continue Watching.
                    val parent = entry.int("series_id")
                    if (
                        entry.str("kind") == "episode" &&
                            parent != null &&
                            entry.obj("series_preview") == null
                    ) {
                        val series = api.get("items/$parent")
                        value =
                            Obj(entry + ("series_preview" to json("title" to series.str("title"))))
                    }
                } catch (_: IllegalArgumentException) {
                    // Invalid optional detail response. Keep the file title.
                } catch (_: java.io.IOException) {
                    // Optional heading metadata must never delay or interrupt playback.
                }
            }
        }
    var reporting by remember { mutableStateOf(false) }
    var controlsHeight by remember { mutableIntStateOf(0) }
    var menuHeight by remember { mutableIntStateOf(0) }
    val touch = mobile()
    var scrub by remember { mutableStateOf<Float?>(null) }
    var timeline by remember { mutableStateOf(false) }
    var controls by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf(false) }
    var timer by remember { mutableIntStateOf(0) }
    var countdown by remember { mutableIntStateOf(10) }
    val focus = remember { FocusRequester() }
    DisposableEffect(Unit) {
        val media = MediaSession.Builder(context, player).setId("ferelix-$file").build()
        val lifecycle = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) player.pause()
        }
        owner.lifecycle.addObserver(lifecycle)
        session.start()
        onDispose {
            owner.lifecycle.removeObserver(lifecycle)
            media.release()
            session.close()
        }
    }
    BackHandler {
        when {
            session.ended || session.failure.isNotEmpty() -> exit()
            info -> info = false
            controls -> {
                timeline = false
                controls = false
            }
            else -> exit()
        }
    }
    LaunchedEffect(controls, timer, session.paused, info, menuHeight, reporting, scrub != null, session.ended) {
        if (session.ended) return@LaunchedEffect
        if (!controls) focus.requestFocus()
        else if (!session.paused && !info && !reporting && scrub == null && menuHeight == 0) {
            delay(5000)
            timeline = false
            controls = false
        }
    }
    var feedback by remember { mutableStateOf<TransportFeedback?>(null) }
    fun indicate(icon: Glyph, distance: Long = 0) {
        controls = true
        timer++
        feedback = TransportFeedback(icon, distance)
    }
    LaunchedEffect(session.paused) {
        if (session.paused && !session.ended && session.failure.isEmpty()) indicate(Glyph.Pause)
        else if (feedback?.icon == Glyph.Pause) feedback = null
    }
    fun jump(delta: Long, keyDown: Boolean = false) {
        if (session.duration <= 0 || delta == 0L) return
        val distance = session.jump(delta, keyDown)
        if (distance == 0L) {
            controls = true
            feedback = null
        } else indicate(if (distance > 0) Glyph.Forward else Glyph.Rewind, distance)
    }
    var autoplay by remember(api, detailId) { mutableStateOf(api.autoplay) }
    LaunchedEffect(api, detailId, detail?.str("kind")) {
        if (detail?.str("kind") == "episode") {
            try {
                autoplay = api.playbackPreferences().autoplay
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Older servers still provide the preference at sign-in.
                autoplay = api.autoplay
            }
        }
    }
    val following = session.following
    // Keep the preview separate from the end-of-playback heartbeat and countdown.
    val preview by
        produceState<DetailPlayback?>(null, detailId, detail?.str("kind"), session.ended) {
            if (detailId != null && detail?.str("kind") == "episode" && !session.ended) {
                try {
                    value = api.get("items/$detailId/continuation?mode=next").readyEpisode()
                } catch (_: java.io.IOException) {
                    // Optional shortcut. Retry at the actual end.
                } catch (_: IllegalArgumentException) {
                    // Ignore malformed optional metadata.
                }
            }
        }
    val preloadNext by remember(session) {
        derivedStateOf {
            preloadWindow(session.position, session.duration, session.segments.firstOrNull { !it.intro }?.start)
        }
    }
    if (preloadNext) {
        PlaybackPreload(api, preview)
    }
    var advancing by remember { mutableStateOf(false) }
    fun playNext(target: DetailPlayback?) {
        val id = target?.item?.int("id") ?: return
        if (advancing || detailId == null) return
        advancing = true
        next(id, target.fileId, target.positionMs, detailId)
    }
    val skip = rememberSkip(session, info || reporting || menuHeight > 0 || scrub != null)
    LaunchedEffect(following, autoplay) {
        if (following != null && autoplay) {
            countdown = 10
            repeat(10) {
                delay(1000)
                countdown--
            }
            playNext(following)
        }
    }
    Box(
        Modifier.fillMaxSize()
            .background(Color.Black)
            .playerConfirm(
                active = !session.ended && session.failure.isEmpty(),
                controlsVisible = controls,
                timeline = timeline,
                showControls = {
                    timeline = false
                    controls = true
                    timer++
                },
                toggle = session::toggle,
                skip = skip?.activate,
            )
            .onPreviewKeyEvent { key ->
                val e = key.nativeKeyEvent
                if (e.action == KeyEvent.ACTION_UP && timeline &&
                    (e.keyCode == KeyEvent.KEYCODE_DPAD_LEFT || e.keyCode == KeyEvent.KEYCODE_DPAD_RIGHT)
                ) {
                    session.releaseJump()
                    return@onPreviewKeyEvent true
                }
                if (
                    e.action != KeyEvent.ACTION_DOWN ||
                        session.ended ||
                        session.failure.isNotEmpty()
                )
                    return@onPreviewKeyEvent false
                timer++
                when (e.keyCode) {
                    KeyEvent.KEYCODE_MEDIA_NEXT -> {
                        if (preview == null) return@onPreviewKeyEvent false
                        playNext(preview)
                        true
                    }
                    KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> {
                        session.toggle()
                        true
                    }
                    KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> {
                        jump(10000)
                        true
                    }
                    KeyEvent.KEYCODE_MEDIA_REWIND -> {
                        jump(-10000)
                        true
                    }
                    KeyEvent.KEYCODE_DPAD_UP -> {
                        controls = true
                        timeline = true
                        true
                    }
                    KeyEvent.KEYCODE_DPAD_DOWN ->
                        if (timeline) {
                            timeline = false
                            true
                        } else if (!controls) {
                            controls = true
                            true
                        } else false
                    KeyEvent.KEYCODE_DPAD_LEFT,
                    KeyEvent.KEYCODE_DPAD_RIGHT ->
                        if (!controls || timeline) {
                            timeline = true
                            jump(
                                (if (e.keyCode == KeyEvent.KEYCODE_DPAD_LEFT) -1 else 1) *
                                    (if (e.repeatCount > 5) 30000L else 10000L),
                                keyDown = true,
                            )
                            true
                        } else false
                    else -> false
                }
            }
            .focusRequester(focus)
            .focusable()
    ) {
        AndroidView(
            factory = {
                PlayerView(it).apply {
                    useController = false
                    setKeepContentOnPlayerReset(true)
                    isFocusable = false
                    keepScreenOn = true
                    this.player = player
                    subtitleView?.setFractionalTextSize(
                        .053f * listOf(1f, 1.25f, 1.5f, .75f)[prefs.choice("size")]
                    )
                }
            },
            modifier = Modifier.fillMaxSize(),
            update = { view ->
                val bottom =
                    when {
                        !controls -> 0
                        touch -> controlsHeight + menuHeight
                        else -> (54 * view.resources.displayMetrics.density).toInt() + menuHeight
                    }
                view.subtitleView?.setPadding(0, 0, 0, bottom)
            },
        )
        if (touch && !session.ended && session.failure.isEmpty()) {
            TouchPlaybackSurface(
                Modifier.matchParentSize(),
                toggle = session::toggle,
                paused = session.paused,
                showControls = {
                    timeline = false
                    controls = it
                    timer++
                },
                seek = { jump(it) },
            )
        }
        if (session.ended && session.resolvingNext && detail?.str("kind") == "episode") {
            Busy()
        } else if (session.ended && following != null) {
            NextEpisodeScreen(
                episode = following.item,
                series = detail?.obj("series_preview")?.str("title").orEmpty(),
                artwork =
                    api.art(
                        following.item.str("poster_url").ifBlank {
                            detail?.str("backdrop_url").orEmpty()
                        }
                    ),
                seconds = countdown.takeIf { autoplay },
                onPlay = { playNext(following) },
                onBack = exit,
            )
        } else Box(
            Modifier.matchParentSize().then(if (touch) Modifier.safeDrawingPadding() else Modifier)
        ) {
            if (session.waiting) Busy()
            if (session.failure.isNotEmpty() || session.ended) {
                Column(
                    Modifier.fillMaxSize().background(Night.copy(alpha = .87f)),
                    verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    if (session.ended) Text(tr(R.string.end))
                    else Text(tr(R.string.failed) + " · " + session.failure)
                    if (!session.ended && detailId != null)
                        Action(tr(R.string.community_report)) { reporting = true }
                    Action(tr(R.string.back), Modifier.initialFocus()) { exit() }
                }
            } else if (controls) {
                PlayerHeading(detail, media)
                if (touch)
                    Action(
                        tr(R.string.back),
                        Modifier.align(Alignment.TopEnd),
                        icon = Glyph.Close,
                        iconOnly = true,
                        click = exit,
                    )
                Column(
                    Modifier.align(Alignment.BottomCenter)
                        .onSizeChanged { controlsHeight = it.height }
                        .fillMaxWidth()
                        .background(
                            Brush.verticalGradient(
                                listOf(Color.Transparent, Color.Black.copy(.88f))
                            )
                        )
                        .padding(
                            horizontal = if (touch) 12.dp else 22.dp,
                            vertical = if (touch) 4.dp else 12.dp,
                        )
                        .padding(top = if (touch) 0.dp else 80.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    val duration = session.duration.coerceAtLeast(1)
                    val progress = (session.previewPosition.toFloat() / duration).coerceIn(0f, 1f)
                    val loaded =
                        if (session.duration > 0)
                            ((session.position + player.totalBufferedDuration).toFloat() / duration).coerceIn(
                                progress,
                                1f,
                            )
                        else progress
                    val split = narrow()
                    val current = scrub?.let { (it * duration).toLong() } ?: session.previewPosition
                    val time = clock(current) + " / " + clock(session.duration)
                    @Composable
                    fun Transport() {
                        Action(
                            tr(if (session.paused) R.string.play else R.string.pause),
                            Modifier.initialFocus(),
                            icon = if (session.paused) Glyph.Play else Glyph.Pause,
                            iconOnly = true,
                        ) {
                            timer++
                            session.toggle()
                        }
                        if (preview != null) NextEpisodeButton { playNext(preview) }
                        if (!split) Text(time, fontSize = 13.sp, maxLines = 1)
                    }
                    if (touch) {
                        Slider(
                            value = scrub ?: progress,
                            enabled = session.duration > 0,
                            onValueChange = { scrub = it },
                            onValueChangeFinished = {
                                scrub?.let {
                                    val target = (it * duration).toLong()
                                    val delta = target - session.position
                                    session.seekTo(target)
                                    if (delta != 0L) indicate(if (delta > 0) Glyph.Forward else Glyph.Rewind)
                                }
                                timer++
                                scrub = null
                            },
                        )
                    } else PlaybackTimeline(progress, loaded, timeline)
                    @Composable
                    fun RowScope.Tracks() {
                        session.file?.let { file ->
                            TrackButtons(
                                file,
                                session.audio,
                                session.sub,
                                session::changeAudio,
                                {
                                    session.sub = it
                                    session.restart(session.position)
                                },
                                compact = true,
                                modifier = Modifier.weight(1f),
                                onMenuHeight = { menuHeight = it },
                            )
                        }
                        if (session.file == null) Spacer(Modifier.weight(1f))
                        val resolutions = session.plan?.list("AvailableResolutions").orEmpty()
                        if (resolutions.isNotEmpty())
                            QualityMenu(
                                resolutions,
                                session.height,
                                session.videoSize,
                                { menuHeight = it },
                                session.file?.track("video")?.technologies().orEmpty(),
                            ) {
                                session.height = it
                                session.restart(session.position)
                            }
                    }
                    if (split) Text(time, fontSize = 13.sp, maxLines = 1)
                    if (
                        split &&
                            (session.file?.let {
                                it.list("audio_tracks").isNotEmpty() ||
                                    it.list("subtitle_tracks").isNotEmpty()
                            } == true ||
                                !session.plan?.list("AvailableResolutions").isNullOrEmpty())
                    ) {
                        Row(
                            Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Tracks()
                        }
                    }
                    Row(
                        Modifier.fillMaxWidth().graphicsLayer {
                            alpha = if (timeline) .55f else 1f
                        },
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Transport()
                        if (split) Spacer(Modifier.weight(1f)) else Tracks()
                        Spacer(Modifier.width(4.dp))
                        if (detailId != null)
                            Action(
                                tr(R.string.community_report),
                                icon = Glyph.Report,
                                iconOnly = true,
                            ) {
                                reporting = true
                            }
                        if (session.plan != null) GammaMenu(session.gamma) { menuHeight = it }
                        Action(tr(R.string.info), icon = Glyph.Info, iconOnly = true) {
                            info = !info
                        }
                    }
                }
            }
            if (!session.ended && session.failure.isEmpty())
                TransportIndicator(feedback) { feedback = null }
            if (skip != null) {
                val bottom = with(androidx.compose.ui.platform.LocalDensity.current) {
                    if (controls) controlsHeight.toDp() else 0.dp
                }
                CatalogueButton(
                    tr(skip.label),
                    Modifier.align(Alignment.BottomEnd).padding(end = 24.dp, bottom = bottom + 16.dp),
                    primary = true,
                    onClick = skip.activate,
                )
            }
            TvNotices(api, true)
            if (reporting && detailId != null)
                IssueSheet(api, detailId, file, session) { reporting = false }
            if (info && !session.ended && session.failure.isEmpty()) {
                PlaybackInfoPanel(session) { info = false }
            }
        }
    }
}

@Composable
internal fun PlaybackTimeline(progress: Float, loaded: Float, focused: Boolean) {
    // Reserve room for the thumb even when unfocused so the timeline stays put.
    val radius = 7.dp
    Box(Modifier.fillMaxWidth().height(radius * 2), contentAlignment = Alignment.Center) {
        Box(
            Modifier.fillMaxWidth()
                .padding(horizontal = radius)
                .height(if (focused) 5.dp else 3.dp)
                .clip(Corners)
                .background(Color(0xff535c69))
        ) {
            Box(Modifier.fillMaxHeight().fillMaxWidth(loaded).background(Color(0xffa4acb7)))
            Box(Modifier.fillMaxHeight().fillMaxWidth(progress).background(Blue))
        }
        if (focused)
            Canvas(Modifier.matchParentSize()) {
                val r = radius.toPx()
                drawCircle(
                    Color.White,
                    radius = r,
                    center =
                        androidx.compose.ui.geometry.Offset(
                            r + (size.width - 2 * r) * progress,
                            center.y,
                        ),
                )
            }
    }
}

@Composable
internal fun PlayerHeading(detail: Obj?, file: Obj?) {
    val episode = detail?.takeIf { it.str("kind") == "episode" }
    val series = episode?.obj("series_preview")?.str("title").orEmpty()
    val title =
        series
            .ifBlank { detail?.str("title").orEmpty() }
            .ifBlank { file?.str("title").orEmpty() }
            .ifBlank { file?.str("file_name").orEmpty() }
    if (title.isBlank()) return
    Column(
        Modifier.fillMaxWidth()
            .background(Brush.verticalGradient(listOf(Color.Black.copy(.8f), Color.Transparent)))
            .padding(
                start = 28.dp,
                end = if (mobile()) 54.dp else 28.dp,
                top = 20.dp,
                bottom = 46.dp,
            ),
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Text(
            title,
            color = Color.White,
            fontWeight = FontWeight.SemiBold,
            fontSize = 22.sp,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        if (episode != null) {
            val line =
                listOfNotNull(
                        episode.int("season_number")?.let { tr(R.string.card_season) + " $it" },
                        episode.int("episode_number")?.let {
                            stringResource(R.string.card_episode_number, it.toString())
                        },
                        episode.str("title").takeIf { series.isNotBlank() && it.isNotBlank() },
                    )
                    .joinToString(" · ")
            if (line.isNotEmpty())
                Text(
                    line,
                    color = Color.White.copy(.86f),
                    fontSize = 15.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
        }
    }
}

@Composable
internal fun QualityMenu(
    resolutions: List<Obj>,
    height: Int,
    size: VideoSize,
    onMenuHeight: (Int) -> Unit,
    technologies: List<String> = emptyList(),
    choose: (Int) -> Unit,
) {
    val original = resolutions.firstOrNull { it.str("is_original") == "true" }
    val w = original?.int("width")
    val h = original?.int("height")
    val scaled =
        height == 0 && size.width > 0 && size.height > 0 && (w != size.width || h != size.height)
    val showSource = !scaled && w != null && h != null
    val auto =
        when {
            scaled -> tr(R.string.auto) + " (${size.width}x${size.height})"
            w != null && h != null -> tr(R.string.original_quality) + " (${w}x${h})"
            else -> tr(R.string.auto)
        }
    val values =
        listOf(0 to auto) +
            resolutions
                .filter { it.str("is_original") != "true" }
                .mapNotNull { it.int("height") }
                .distinct()
                .map { it to "${it}p" }
    val label = if (height > 0) "${height}p" else auto
    if (values.size > 1)
        ChoiceMenu(
            label,
            Glyph.Quality,
            values,
            height,
            technologies = if (showSource) mapOf(0 to technologies) else emptyMap(),
            onMenuHeight = onMenuHeight,
            choose = choose,
        )
    else
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Symbol(Glyph.Quality, Color.White, 17.dp)
            Text(label, fontSize = 14.sp, maxLines = 1)
            if (height == 0 && showSource) TrackBadges(technologies)
        }
}

@Composable
internal fun TouchPlaybackSurface(
    modifier: Modifier,
    paused: Boolean,
    toggle: () -> Unit,
    showControls: (Boolean) -> Unit,
    seek: (Long) -> Unit,
) {
    val tap by rememberUpdatedState {
        showControls(!paused)
        toggle()
    }
    val jump by rememberUpdatedState(seek)
    Box(
        modifier.pointerInput(Unit) {
            detectTapGestures(
                onTap = { tap() },
                onDoubleTap = { jump(tapSeek(it.x, size.width)) },
            )
        }
    )
}
