@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package com.ferelix.tv

import android.view.KeyEvent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.key.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.*
import androidx.compose.ui.viewinterop.AndroidView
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
import kotlinx.coroutines.delay

fun clock(ms: Long): String {
    val sec = ms / 1000
    return "%02d:%02d:%02d".format(sec / 3600, sec / 60 % 60, sec % 60)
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
    next: (Int, Int, Long) -> Unit,
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val ass = remember { AssHandler(AssRenderType.CUES) }
    val player = remember {
        val subtitles = AssSubtitleParserFactory(ass)
        val sources =
            DefaultMediaSourceFactory(
                    OkHttpDataSource.Factory(api.http.forPlayback()),
                    DefaultExtractorsFactory().withAssMkvSupport(subtitles, ass),
                )
                .setSubtitleParserFactory(subtitles)
        ExoPlayer.Builder(context)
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
    val session = remember { Playback(api, player, ass, prefs, item, file, at, audio, sub, from) }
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
            controls -> controls = false
            else -> exit()
        }
    }
    LaunchedEffect(controls, timer, session.paused, info) {
        if (!controls) focus.requestFocus()
        else if (!session.paused && !info) {
            delay(5000)
            controls = false
        }
    }
    val following = session.following
    fun playNext() {
        val id = following?.obj("item")?.int("id") ?: return
        next(
            id,
            following.int("media_file_id") ?: return,
            (following.num("position_seconds") * 1000).toLong(),
        )
    }
    LaunchedEffect(following) {
        if (following != null && api.autoplay) {
            repeat(10) {
                delay(1000)
                countdown--
            }
            playNext()
        }
    }
    Box(
        Modifier.fillMaxSize()
            .background(Color.Black)
            .onPreviewKeyEvent { key ->
                val e = key.nativeKeyEvent
                if (
                    e.action != KeyEvent.ACTION_DOWN ||
                        session.ended ||
                        session.failure.isNotEmpty()
                )
                    return@onPreviewKeyEvent false
                timer++
                when (e.keyCode) {
                    KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> {
                        session.toggle()
                        true
                    }
                    KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> {
                        session.seek(10000)
                        true
                    }
                    KeyEvent.KEYCODE_MEDIA_REWIND -> {
                        session.seek(-10000)
                        true
                    }
                    KeyEvent.KEYCODE_DPAD_CENTER,
                    KeyEvent.KEYCODE_ENTER,
                    KeyEvent.KEYCODE_DPAD_UP,
                    KeyEvent.KEYCODE_DPAD_DOWN ->
                        if (!controls) {
                            controls = true
                            true
                        } else false
                    KeyEvent.KEYCODE_DPAD_LEFT,
                    KeyEvent.KEYCODE_DPAD_RIGHT ->
                        if (!controls) {
                            session.seek(
                                (if (e.keyCode == KeyEvent.KEYCODE_DPAD_LEFT) -1 else 1) *
                                    (if (e.repeatCount > 5) 30000L else 10000L)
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
                    isFocusable = false
                    keepScreenOn = true
                    this.player = player
                    subtitleView?.setFractionalTextSize(
                        .053f * listOf(1f, 1.25f, 1.5f, .75f)[prefs.choice("size")]
                    )
                }
            },
            modifier = Modifier.fillMaxSize(),
        )
        if (session.waiting) Busy()
        if (session.failure.isNotEmpty() || session.ended) {
            Column(
                Modifier.fillMaxSize().background(Night.copy(alpha = .87f)),
                verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (session.ended) {
                    Text(tr(R.string.end))
                    if (following != null)
                        Action(
                            tr(R.string.play_next) +
                                " · " +
                                following.obj("item")?.str("title") +
                                if (api.autoplay) "  ($countdown)" else "",
                            Modifier.initialFocus(),
                            true,
                        ) {
                            playNext()
                        }
                } else Text(tr(R.string.failed) + " · " + session.failure)
                Action(tr(R.string.back), Modifier.initialFocus()) { exit() }
            }
        } else if (controls) {
            Column(
                Modifier.align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black)))
                    .padding(30.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(session.file?.str("file_name").orEmpty(), maxLines = 1)
                LinearProgressIndicator(
                    progress = { session.position.toFloat() / session.duration.coerceAtLeast(1) },
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Action(
                        tr(if (session.paused) R.string.play else R.string.pause),
                        Modifier.initialFocus(),
                    ) {
                        session.toggle()
                    }
                    Action("−10 s") { session.seek(-10000) }
                    Action("+10 s") { session.seek(10000) }
                    Text(
                        clock(session.position) + " / " + clock(session.duration),
                        fontSize = 14.sp,
                    )
                    Action(tr(R.string.info)) { info = !info }
                    val values =
                        listOf(0) +
                            session.plan
                                ?.list("AvailableResolutions")
                                .orEmpty()
                                .filter { it.str("is_original") != "true" }
                                .mapNotNull { it.int("height") }
                    if (values.size > 1)
                        Action(
                            tr(R.string.quality) +
                                " · " +
                                if (session.height == 0) tr(R.string.auto) else "${session.height}p"
                        ) {
                            session.height =
                                values[(values.indexOf(session.height) + 1) % values.size]
                            session.restart(session.position)
                        }
                }
                session.file?.let {
                    TrackButtons(
                        it,
                        session.audio,
                        session.sub,
                        {
                            session.audio = it
                            session.restart(session.position)
                        },
                        {
                            session.sub = it
                            session.restart(session.position)
                        },
                    )
                }
            }
        }
        if (info) {
            val video = session.file?.track("video")
            val format = player.videoFormat
            val plan = session.plan
            val fps = format?.frameRate?.takeIf { it > 0 } ?: video?.num("fps")?.takeIf { it > 0 }
            val kbps =
                session.file?.num("bitrate")?.takeIf { it > 0 }?.let { "${(it/1000).toInt()} kbps" }
            val report =
                listOfNotNull(
                    plan?.str("PlayMethod") +
                        " · " +
                        plan?.str("TranscodingType") +
                        " · " +
                        plan?.str("Container"),
                    session.reason
                        .ifBlank {
                            plan?.get("TranscodeReasons")?.toString().orEmpty().trim('[', ']')
                        }
                        .takeIf { it.isNotBlank() }
                        ?.let { tr(R.string.reason) + "  " + it },
                    "${video?.str("codec")} ${video?.str("profile")} · ${video?.str("color_transfer")?.takeUnless{it=="unknown"}?:"—"} · ${kbps?:"—"}",
                    "${format?.width} × ${format?.height} · ${fps?:"—"} fps · ${format?.sampleMimeType}",
                    session.decoder,
                    player.videoDecoderCounters
                        ?.let { tr(R.string.dropped) + "  " + session.dropped }
                        .orEmpty(),
                    "${player.audioFormat?.sampleMimeType} · ${player.audioFormat?.channelCount} ch · ${session.output} · ${plan?.str("SubtitleDeliveryMethod")}",
                )
            Text(
                report.joinToString("\n"),
                Modifier.padding(25.dp)
                    .background(Night.copy(alpha = .92f), Corners)
                    .padding(18.dp),
                fontSize = 14.sp,
                lineHeight = 20.sp,
            )
        }
    }
}
