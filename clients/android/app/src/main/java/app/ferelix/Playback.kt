@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.util.Base64
import android.util.Log
import androidx.compose.runtime.*
import androidx.media3.common.*
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.SeekParameters
import androidx.media3.exoplayer.analytics.AnalyticsListener
import androidx.media3.exoplayer.audio.AudioSink
import io.github.peerless2012.ass.media.AssHandler
import java.io.IOException
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.Request

internal fun Obj.readyEpisode(): DetailPlayback? {
    if (str("status") != "ready") return null
    val episode = obj("item") ?: return null
    if (episode.int("id") == null) return null
    return DetailPlayback(
        episode,
        int("media_file_id") ?: return null,
        (num("position_seconds") * 1000).toLong(),
    )
}

/** Owns exactly one server session. Serialize timeline changes against heartbeats and shutdown. */
class Playback(
    val api: Api,
    val player: ExoPlayer,
    val ass: AssHandler,
    val prefs: Options,
    val itemId: Int,
    val fileId: Int,
    at: Long,
    initialAudio: Int,
    initialSub: Int,
    val from: Int,
    private val loads: PlaybackLoadPolicy,
    private val control: StartupControl,
    private val rewind: java.io.Closeable? = null,
) : Player.Listener {
    var decoder by mutableStateOf("")
    var output by mutableStateOf("")
    var reason by mutableStateOf("")
    private var fonts: Map<String, ByteArray>? = null
    private val diagnostics =
        object : AnalyticsListener {
            override fun onVideoDecoderInitialized(
                eventTime: AnalyticsListener.EventTime,
                decoderName: String,
                initializedTimestampMs: Long,
                initializationDurationMs: Long,
            ) {
                decoder = decoderName
            }

            override fun onAudioTrackInitialized(
                eventTime: AnalyticsListener.EventTime,
                audioTrackConfig: AudioSink.AudioTrackConfig,
            ) {
                output =
                    if (
                        audioTrackConfig.encoding in
                            listOf(
                                C.ENCODING_PCM_16BIT,
                                C.ENCODING_PCM_FLOAT,
                                C.ENCODING_PCM_24BIT,
                                C.ENCODING_PCM_32BIT,
                            )
                    )
                        "PCM"
                    else "Passthrough"
            }
        }
    private val caps = Capabilities(api.context, prefs)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    internal val gamma = PlayerGamma(player, prefs, scope)
    private val gate = Mutex()
    private var session = ""
    val reportSession
        get() = session.takeIf { it.isNotBlank() }

    private var token = ""
    private var generation = 0
    var jobId by mutableStateOf<String?>(null)
        private set

    private var offset = 0L
    private var stage = 0
    private var epoch = 0
    private var closed = false
    private var applied = false
    private var networkRetries = 0
    private var startedAt = 0L
    private var routeReady = false
    private val audioManager = api.context.getSystemService(AudioManager::class.java)
    private val routes =
        object : AudioDeviceCallback() {
            override fun onAudioDevicesAdded(devices: Array<out AudioDeviceInfo>) {
                if (routeReady && plan != null) restart(position)
                routeReady = true
            }

            override fun onAudioDevicesRemoved(devices: Array<out AudioDeviceInfo>) {
                if (plan != null) restart(position)
            }
        }
    var file by mutableStateOf<Obj?>(null)
    var plan by mutableStateOf<Obj?>(null)
    var videoSize by mutableStateOf(VideoSize.UNKNOWN)

    override fun onVideoSizeChanged(size: VideoSize) {
        videoSize = size
    }

    var audio by mutableIntStateOf(initialAudio)
    var sub by mutableIntStateOf(initialSub)
    var height by mutableIntStateOf(0)
    var segments by mutableStateOf(emptyList<SkipRange>())
        private set

    var position by mutableLongStateOf(at)
    var waiting by mutableStateOf(true)
    var failure by mutableStateOf("")
    var ended by mutableStateOf(false)
    var resolvingNext by mutableStateOf(false)
        private set

    var following by mutableStateOf<DetailPlayback?>(null)
    var paused by mutableStateOf(false)
    var dropped by mutableIntStateOf(0)
    val duration
        get() = ((file?.num("duration") ?: 0.0) * 1000).toLong()

    private val key
        get() = "failed:${api.server.hashCode()}:$fileId:$audio:$sub:${file?.str("updated_at")}"

    private val direct
        get() = plan?.str("PlayMethod") == "DirectPlay"

    private var action: Job? = null
    private val jumps = SeekBurst(scope) { seekTo(it, quick = true) }
    val previewPosition
        get() = jumps.target ?: position

    private fun resolveTracks(f: Obj) {
        if (audio == -2)
            audio = f.int("default_audio_stream_index") ?: f.track("audio")?.index ?: -1
        if (sub == -2) sub = f.int("default_subtitle_stream_index") ?: -1
    }

    private suspend fun openSession(f: Obj, hot: Boolean) {
        val result =
            api.call(
                    "playback-sessions",
                    json(
                        "media_file_id" to fileId,
                        "continuation_from_item_id" to from.takeIf { it > 0 },
                        "item_id" to itemId.takeIf { it > 0 },
                        "duration_seconds" to f.num("duration"),
                        "prepared_session_id" to session.takeIf { hot },
                    ),
                )
                .jsonObject
        session = result.str("id")
        if (!hot) token = result.str("media_access_token")
    }

    internal suspend fun prime(f: Obj, grant: Obj) {
        file = f
        resolveTracks(f)
        stage = prefs.choice(key)
        session = grant.str("id")
        token = grant.str("media_access_token")
        generation = 1
        startedAt = position
        val response = requireNotNull(grant.obj("info"))
        val job = grant.str("job_id")
        val result =
            json(
                "url" to "/api/v1/stream/$fileId",
                "job_id" to job,
                "playlist_url" to "/api/v1/hls/$job/playlist.m3u8",
            )
        prepareSource(f, response, response.list("MediaSources").first(), result, true)
    }

    internal fun discard() {
        scope.cancel()
        player.release()
        rewind?.close()
    }

    private suspend fun prepareSource(
        f: Obj,
        response: Obj,
        info: Obj,
        result: Obj,
        priming: Boolean,
    ) {
        segments = skipRanges(response)
        plan = info
        jobId = result.str("job_id").ifBlank { null }
        offset = if (direct) 0 else position
        val url = scoped(result.str(if (direct) "url" else "playlist_url"))
        if (!direct && !priming) ready(url)
        val media = MediaItem.Builder().setUri(url).setMediaId(fileId.toString())
        if (!direct) media.setMimeType(MimeTypes.APPLICATION_M3U8)
        val subtitle = info.str("SubtitleUrl")
        if (subtitle.isNotEmpty()) {
            if ("original=true" in subtitle && fonts == null) {
                fonts =
                    withContext(Dispatchers.IO) {
                        runCatching {
                                val req =
                                    Request.Builder()
                                        .url(scoped("/api/v1/subtitle-fonts/$fileId"))
                                        .build()
                                api.http.newCall(req).execute().use { response ->
                                    check(response.isSuccessful)
                                    Json.parseToJsonElement(response.body!!.string())
                                        .jsonObject
                                        .mapValues {
                                            Base64.decode(
                                                it.value.jsonPrimitive.content,
                                                Base64.DEFAULT,
                                            )
                                        }
                                }
                            }
                            .getOrDefault(emptyMap())
                    }
            }
            val delay = delays[prefs.choice("delay")]
            val uri =
                android.net.Uri.parse(scoped(subtitle))
                    .buildUpon()
                    .appendQueryParameter("offset_ms", (offset - delay).toString())
                    .build()
            media.setSubtitleConfigurations(
                listOf(
                    MediaItem.SubtitleConfiguration.Builder(uri)
                        .setMimeType(
                            if ("original=true" in subtitle) MimeTypes.TEXT_SSA
                            else MimeTypes.TEXT_VTT
                        )
                        .setSelectionFlags(C.SELECTION_FLAG_DEFAULT)
                        .setId("external")
                        .build()
                )
            )
        }
        player.trackSelectionParameters =
            player.trackSelectionParameters
                .buildUpon()
                .clearOverrides()
                .setTrackTypeDisabled(
                    C.TRACK_TYPE_TEXT,
                    sub < 0 || info.str("SubtitleDeliveryMethod") == "Encode",
                )
                .build()
        player.setMediaItem(media.build(), position - offset)
        if ("original=true" in subtitle)
            fonts?.forEach { (name, bytes) -> ass.addFont(name, bytes) }
        gamma.beforePrepare(gammaProfile(f.track("video"), info, caps.hdr().isNotEmpty()))
        player.prepare()
        player.playWhenReady = !priming && !paused
    }

    fun start() {
        player.addListener(this)
        player.addAnalyticsListener(diagnostics)
        audioManager.registerAudioDeviceCallback(routes, null)
        scope.launch {
            try {
                val f = file ?: api.get("media/$fileId")
                file = f
                resolveTracks(f)
                val hot = session.isNotEmpty()
                if (hot) {
                    control.preparing = false
                    waiting = false
                    onVideoSizeChanged(player.videoSize)
                    player.playWhenReady = !paused
                }
                gate.withLock {
                    withContext(NonCancellable) {
                        try {
                            openSession(f, hot)
                        } catch (e: IOException) {
                            if (!hot || e.httpStatus() != 409) throw e
                            player.stop()
                            player.clearMediaItems()
                            plan = null
                            jobId = null
                            generation = 0
                            session = ""
                            waiting = true
                            openSession(f, false)
                        }
                    }
                }
                ensureActive()
                if (generation == 0) restart(position) else onTracksChanged(player.currentTracks)
                while (isActive) {
                    delay(5000)
                    gate.withLock {
                        if (!waiting && failure.isEmpty() && !ended) {
                            val before = epoch
                            try {
                                beat()
                            } catch (e: IOException) {
                                if (before != epoch || ended || closed || failure.isNotEmpty())
                                    return@withLock
                                val status = e.httpStatus()
                                // The session survives a reboot even if its FFmpeg job did not.
                                if (lostEncoder(status, jobId != null)) {
                                    if (!loads.bufferedHls) {
                                        if (networkRetries++ >= 2) throw e
                                        restart(position, stage)
                                    }
                                } else if (!temporaryFailure(status)) throw e
                            }
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            }
        }
        scope.launch {
            while (isActive) {
                delay(400)
                if (!waiting && !ended && player.playbackState == Player.STATE_READY)
                    position = offset + player.currentPosition
                if (position >= startedAt + 10_000) networkRetries = 0
                loads.bufferedHls =
                    jobId != null &&
                        player.playbackState == Player.STATE_READY &&
                        player.totalBufferedDuration > 2500
                dropped = player.videoDecoderCounters?.droppedBufferCount ?: 0
            }
        }
    }

    private fun scoped(path: String): String {
        require(path.startsWith("/api/v1/"))
        return (api.server + path)
            .toHttpUrl()
            .newBuilder()
            .setQueryParameter("session_id", session)
            .setQueryParameter("media_token", token)
            .build()
            .toString()
    }

    private suspend fun ready(url: String) =
        withContext(Dispatchers.IO) {
            val head = Request.Builder().url(url).head().build()
            repeat(45) {
                ensureActive()
                val status = api.get("hls/$jobId/status").str("status")
                if (status in listOf("failed", "stopping", "cancelled"))
                    throw IOException("HLS $status")
                if (status == "running" || status == "completed") {
                    if (api.startup.newCall(head).execute().use { it.isSuccessful })
                        return@withContext
                }
                delay(600)
            }
            throw IOException("HLS timeout")
        }

    fun restart(at: Long, fallback: Int = prefs.choice(key)) {
        val f = file ?: return
        if (closed || session.isEmpty()) return
        jumps.cancel()
        stage = fallback
        val current = ++epoch
        position = at.coerceIn(0, duration.takeIf { it > 0 } ?: Long.MAX_VALUE)
        startedAt = position
        waiting = true
        failure = ""
        ended = false
        loads.bufferedHls = false
        player.stop()
        player.clearMediaItems()
        applied = false
        action?.cancel()
        action = scope.launch {
            try {
                gate.withLock {
                    val body =
                        withContext(Dispatchers.Default) {
                            caps.request(f, audio, sub, height, stage)
                        }
                    reason =
                        when {
                            height > 0 -> "RequestedResolution"
                            stage > 0 -> "DirectPlayError"
                            body.str("AllowVideoStreamCopy") == "false" -> caps.videoReason
                            body.str("AllowAudioStreamCopy") == "false" -> "AudioCodecNotSupported"
                            else -> ""
                        }
                    val response = api.call("playback-info/$fileId", body).jsonObject
                    val info = response.list("MediaSources").first()
                    require(info.str("PlayMethod") != "None")
                    generation++
                    val payload =
                        Obj(
                            body +
                                json(
                                    "PlaybackSessionId" to session,
                                    "PlaybackGeneration" to generation,
                                    "StartTimeSeconds" to position / 1000.0,
                                )
                        )
                    val result = api.call("start-stream/$fileId", payload).jsonObject
                    ensureActive()
                    if (current != epoch) return@withLock
                    prepareSource(f, response, info, result, false)
                    try {
                        beat()
                    } catch (e: IOException) {
                        if (!temporaryFailure(e.httpStatus())) throw e
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (current == epoch) fail(e)
            }
        }
    }

    private suspend fun beat(buffering: Boolean = player.playbackState == Player.STATE_BUFFERING) {
        if (session.isEmpty() || plan == null) return
        val reply =
            api.call(
                    "playback-sessions/$session/heartbeat",
                    json(
                        "playback_generation" to generation,
                        "position_seconds" to position / 1000.0,
                        "duration_seconds" to duration / 1000.0,
                        "is_paused" to paused,
                        "is_buffering" to buffering,
                        "play_method" to plan?.str("PlayMethod"),
                        "transcoding_type" to plan?.str("TranscodingType")?.ifBlank { null },
                        "transcoding_job_id" to jobId,
                        "video_stream_index" to file?.track("video")?.index,
                        "audio_stream_index" to audio.takeIf { it >= 0 },
                        "subtitle_stream_index" to sub.takeIf { it >= 0 },
                    ),
                )
                .jsonObject
        if (reply.str("kicked") == "true" || reply.obj("session")?.str("status") != "active")
            throw IllegalStateException("Playback session closed")
    }

    fun jump(delta: Long, keyDown: Boolean): Long = jumps.step(position, duration, delta, keyDown)

    fun releaseJump() = jumps.release()

    fun seekTo(target: Long, quick: Boolean = false) {
        jumps.cancel()
        val at = target.coerceIn(0, (duration - 500).coerceAtLeast(0))
        if (
            !waiting &&
                (direct ||
                    (player.isCurrentMediaItemSeekable && localHlsRewind(at, position, offset)))
        ) {
            position = at
            // With no sync frame in range Media3 falls back to the earliest allowed time.
            // Keep the requested position as that lower bound. Slider and resume stay exact.
            if (quick) player.setSeekParameters(SeekParameters(0, 500_000))
            player.seekTo(at - offset)
            if (quick) player.setSeekParameters(SeekParameters.EXACT)
        } else restart(at)
    }

    fun toggle() {
        // Before the first prepare, playWhenReady is still false even with autoplay pending.
        paused = !paused
        player.playWhenReady = !paused
    }

    override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
        paused = !playWhenReady
    }

    // Retain the Matroska extractor and active ASS cues when switching a local audio track.
    fun changeAudio(index: Int) {
        audio = index
        val tracks = player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_AUDIO }
        val sources = file?.list("audio_tracks").orEmpty().sortedBy { it.index }
        val group = tracks.getOrNull(sources.indexOfFirst { it.index == index })
        if (
            direct &&
                tracks.size == sources.size &&
                group?.isSupported == true &&
                sources.any { it.index == index && caps.supportsAudio(it) }
        ) {
            player.trackSelectionParameters =
                player.trackSelectionParameters
                    .buildUpon()
                    .setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, 0))
                    .build()
        } else restart(position)
    }

    override fun onTracksChanged(tracks: Tracks) {
        if (applied || tracks.groups.isEmpty() || plan == null) return
        applied = true
        val params = player.trackSelectionParameters.buildUpon()
        fun select(type: Int, kind: String, index: Int): Boolean {
            val groups = tracks.groups.filter { it.type == type }
            val order =
                file!!
                    .list(kind + "_tracks")
                    .sortedBy { it.index }
                    .indexOfFirst { it.index == index }
            if (
                type == C.TRACK_TYPE_TEXT &&
                    plan?.str("SubtitleDeliveryMethod") == "Embed" &&
                    groups.size != file!!.list("subtitle_tracks").size
            )
                return false
            val group =
                if (type == C.TRACK_TYPE_TEXT && plan?.str("SubtitleDeliveryMethod") == "External")
                    groups.find { it.getTrackFormat(0).id?.contains("external") == true }
                        ?: groups.lastOrNull()
                else groups.getOrNull(order)
            if (type == C.TRACK_TYPE_AUDIO && groups.size != file!!.list("audio_tracks").size)
                return false
            if (group == null || !group.isSupported) return false
            params.setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, 0))
            return true
        }
        if (
            (direct && audio >= 0 && !select(C.TRACK_TYPE_AUDIO, "audio", audio)) ||
                (sub >= 0 &&
                    plan?.str("SubtitleDeliveryMethod") != "Encode" &&
                    !select(C.TRACK_TYPE_TEXT, "subtitle", sub))
        ) {
            if (direct) {
                scope.launch {
                    yield()
                    restart(position, 1)
                }
                return
            }
            fail(IOException("Subtitle"))
            return
        }
        player.trackSelectionParameters = params.build()
    }

    override fun onPlaybackStateChanged(state: Int) {
        if (state == Player.STATE_READY) waiting = false
        if (state == Player.STATE_ENDED && !ended) {
            val pending = jumps.target
            if (pending != null && pending < position) {
                seekTo(pending)
                return
            }
            jumps.cancel()
            resolvingNext = true
            ended = true
            if (duration > 0) position = duration
            scope.launch {
                runCatching {
                    gate.withLock { beat() }
                    val source = itemId.takeIf { it > 0 } ?: file?.int("item_id")
                    if (source != null)
                        following = api.get("items/$source/continuation?mode=next").readyEpisode()
                }
                resolvingNext = false
            }
        }
    }

    override fun onPlayerError(error: PlaybackException) {
        if (closed) return
        val code = error.errorCode
        if (
            !gamma.failed &&
                gamma.steps != 0 &&
                (code == PlaybackException.ERROR_CODE_VIDEO_FRAME_PROCESSOR_INIT_FAILED ||
                    code == PlaybackException.ERROR_CODE_VIDEO_FRAME_PROCESSING_FAILED)
        ) {
            gamma.disable()
            player.prepare()
            return
        }
        if (code in 2000..2999) {
            val status = (error.cause as? IOException)?.httpStatus()
            if (!temporaryFailure(status) && !lostEncoder(status, jobId != null)) {
                fail(error)
                return
            }
            if (!waiting) position = offset + player.currentPosition
            waiting = true
            val failedEpoch = epoch
            if (networkRetries++ < 2)
                scope.launch {
                    delay(1000)
                    if (epoch == failedEpoch && failure.isEmpty() && !ended)
                        restart(position, stage)
                }
            else fail(error)
            return
        }
        val step =
            when {
                code in 5000..5999 -> maxOf(stage + 1, 2)
                code in 4000..4999 -> 3
                else -> stage + 1
            }
        if (step > 3 || plan?.str("TranscodingType") == "full") {
            fail(error)
            return
        }
        prefs.set(key, step)
        scope.launch {
            yield()
            restart(position, step)
        }
    }

    private fun fail(e: Exception) {
        epoch++
        jumps.cancel()
        Log.w("Ferelix", "Playback failed: ${e.javaClass.simpleName}")
        player.pause()
        failure =
            if (e is HttpFailure) "HTTP ${e.status}"
            else if (e is PlaybackException) e.errorCodeName else e.javaClass.simpleName
        waiting = false
    }

    fun close() {
        if (closed) return
        closed = true
        audioManager.unregisterAudioDeviceCallback(routes)
        val buffering = player.playbackState == Player.STATE_BUFFERING
        player.removeListener(this)
        if (!waiting && !ended && player.playbackState == Player.STATE_READY)
            position = offset + player.currentPosition
        scope.cancel()
        player.release()
        rewind?.close()
        api.playbackClosing = CoroutineScope(Dispatchers.Main).launch {
            gate.withLock {
                if (session.isNotEmpty()) {
                    if (!waiting && !buffering && failure.isEmpty()) runCatching { beat(false) }
                    runCatching { api.call("playback-sessions/$session", method = "DELETE") }
                }
            }
        }
    }
}
