package app.ferelix

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import java.util.UUID
import kotlinx.coroutines.*
import kotlinx.serialization.json.JsonObject

internal fun preloadWindow(time: Long, duration: Long, credits: Long?): Boolean =
    time > 0 && duration > 0 &&
        (duration - time <= 60_000 || (credits != null && time in credits - 60_000..credits + 10_000))

@Composable
internal fun PlaybackPreload(
    api: Api,
    target: DetailPlayback?,
    file: Obj? = null,
    audio: Int = -2,
    subtitle: Int = -2,
) {
    if (target == null) return
    val id = target.fileId
    LaunchedEffect(api, id, target.positionMs, file, audio, subtitle) {
        delay(1500)
        val token = UUID.randomUUID().toString()
        var sent = false
        try {
            val source = file ?: api.get("media/$id")
            val body = withContext(Dispatchers.Default) {
                val prefs = Options(api.context)
                val a = if (audio == -2) source.int("default_audio_stream_index")
                    ?: source.track("audio")?.index ?: -1 else audio
                val sub = if (subtitle == -2) source.int("default_subtitle_stream_index") ?: -1 else subtitle
                val key = "failed:${api.server.hashCode()}:$id:$a:$sub:${source.str("updated_at")}"
                val request = Capabilities(api.context, prefs).request(source, a, sub, 0, prefs.choice(key))
                JsonObject(request + json("StartTimeSeconds" to target.positionMs / 1000.0))
            }
            sent = true
            api.call("prepare-playback/$id?token=$token", body)
            awaitCancellation()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Optional, including when connected to an older server.
        } finally {
            if (sent) withContext(NonCancellable) {
                runCatching { withTimeout(3000) { api.call("prepare-playback?token=$token", method = "DELETE") } }
            }
        }
    }
}
