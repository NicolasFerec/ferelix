@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.media3.common.Player
import androidx.media3.exoplayer.LoadControl
import androidx.media3.exoplayer.analytics.PlayerId
import androidx.media3.exoplayer.source.TrackGroupArray
import androidx.media3.exoplayer.trackselection.ExoTrackSelection
import java.util.UUID
import kotlinx.coroutines.*
import kotlinx.serialization.json.JsonObject

class StartupControl(private val delegate: LoadControl, @Volatile var preparing: Boolean) :
    LoadControl {
    override fun onPrepared(playerId: PlayerId) = delegate.onPrepared(playerId)

    override fun onStopped(playerId: PlayerId) = delegate.onStopped(playerId)

    override fun onReleased(playerId: PlayerId) = delegate.onReleased(playerId)

    override fun getAllocator(playerId: PlayerId) = delegate.getAllocator(playerId)

    override fun getBackBufferDurationUs(playerId: PlayerId) =
        delegate.getBackBufferDurationUs(playerId)

    override fun retainBackBufferFromKeyframe(playerId: PlayerId) =
        delegate.retainBackBufferFromKeyframe(playerId)

    override fun onTracksSelected(
        parameters: LoadControl.Parameters,
        tracks: TrackGroupArray,
        selections: Array<out ExoTrackSelection?>,
    ) = delegate.onTracksSelected(parameters, tracks, selections)

    override fun shouldStartPlayback(parameters: LoadControl.Parameters) =
        delegate.shouldStartPlayback(parameters)

    override fun shouldContinueLoading(parameters: LoadControl.Parameters): Boolean =
        (!preparing || parameters.bufferedDurationUs < 6_000_000L) &&
            delegate.shouldContinueLoading(parameters)
}

internal class WarmPlayback(val playback: Playback, val audio: Int, val subtitle: Int) {
    var claimed = false

    fun matches(item: Int, file: Int, at: Long, a: Int, s: Int) =
        playback.itemId == item &&
            playback.fileId == file &&
            playback.position == at &&
            audio == a &&
            subtitle == s &&
            playback.player.playbackState == Player.STATE_READY
}

internal fun preloadWindow(time: Long, duration: Long, credits: Long?): Boolean =
    time > 0 &&
        duration > 0 &&
        (duration - time <= 60_000 ||
            (credits != null && time in credits - 60_000..credits + 10_000))

@Composable
internal fun PlaybackPreload(
    api: Api,
    target: DetailPlayback?,
    file: Obj? = null,
    audio: Int = -2,
    subtitle: Int = -2,
    isFile: Boolean = false,
) {
    if (target == null) return
    val id = target.fileId
    val itemId = if (isFile) 0 else target.item.int("id") ?: 0
    LaunchedEffect(api, id, itemId, target.positionMs, file, audio, subtitle) {
        delay(200)
        var warm: WarmPlayback? = null
        val token = UUID.randomUUID().toString()
        var sent = false
        try {
            val source = file ?: api.get("media/$id")
            val body =
                withContext(Dispatchers.Default) {
                    val prefs = Options(api.context)
                    val a =
                        if (audio == -2)
                            source.int("default_audio_stream_index")
                                ?: source.track("audio")?.index
                                ?: -1
                        else audio
                    val sub =
                        if (subtitle == -2) source.int("default_subtitle_stream_index") ?: -1
                        else subtitle
                    val key =
                        "failed:${api.server.hashCode()}:$id:$a:$sub:${source.str("updated_at")}"
                    val request =
                        Capabilities(api.context, prefs)
                            .request(source, a, sub, 0, prefs.choice(key))
                    JsonObject(request + json("StartTimeSeconds" to target.positionMs / 1000.0))
                }
            // A closing encoder is still busy until the session DELETE finishes.
            api.playbackClosing?.join()
            sent = true
            // During an existing playback leave the only hardware decoder to it.
            val grant =
                api.call("prepare-playback/$id?token=$token&buffer=${file!=null}", body) as? Obj
            if (file != null && grant != null)
                withContext(Dispatchers.Main.immediate) {
                    val playback =
                        createPlayback(
                            api,
                            Options(api.context),
                            itemId,
                            id,
                            target.positionMs,
                            audio,
                            subtitle,
                            0,
                            preparing = true,
                            bitrate = file.num("bitrate"),
                        )
                    warm = WarmPlayback(playback, audio, subtitle)
                    playback.prime(file, grant)
                    api.warm = warm
                    delay(80_000)
                }
            else awaitCancellation()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Optional, including when connected to an older server.
        } finally {
            if (sent)
                withContext(NonCancellable + Dispatchers.Main.immediate) {
                    val current = warm
                    if (current != null) {
                        delay(100)
                        if (api.warm === warm) api.warm = null
                        if (current.claimed) return@withContext
                        current.playback.discard()
                    }
                    runCatching {
                        withTimeout(3000) {
                            api.call("prepare-playback?token=$token", method = "DELETE")
                        }
                    }
                }
        }
    }
}
