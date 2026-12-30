@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import androidx.compose.runtime.*
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import kotlinx.coroutines.*

internal enum class GammaProfile(val label: Int) {
    SDR(R.string.gamma_sdr),
    HDR_ON_SDR(R.string.gamma_hdr_sdr),
    HDR_ON_HDR(R.string.gamma_hdr_hdr),
}

internal fun gammaProfile(video: Obj?, plan: Obj, hdrDisplay: Boolean): GammaProfile {
    if (plan.str("PlayMethod") == "Transcode" && plan.str("TranscodingType") != "audio-only")
        return GammaProfile.SDR
    val hdr = video?.str("color_transfer") in setOf("smpte2084", "arib-std-b67", "hlg") ||
        video?.int("dv_profile") != null
    return when {
        !hdr -> GammaProfile.SDR
        hdrDisplay -> GammaProfile.HDR_ON_HDR
        else -> GammaProfile.HDR_ON_SDR
    }
}

// Positive steps brighten the picture. Keep the saved setting independent per display profile.
internal fun gammaExponent(steps: Int) = (100 - steps.coerceIn(-30, 30)) / 100f

internal class PlayerGamma(
    private val player: ExoPlayer,
    private val prefs: Options,
    private val scope: CoroutineScope,
) {
    private var refresh: Job? = null
    private val effect = GammaEffect()
    private var initialized = false
    var profile by mutableStateOf(GammaProfile.SDR)
        private set
    var steps by mutableIntStateOf(0)
        private set
    var failed by mutableStateOf(false)
        private set

    private val key get() = "gamma:${profile.name}"

    fun beforePrepare(source: GammaProfile) {
        refresh?.cancel()
        profile = source
        steps = if (failed) 0 else prefs.choice(key).takeIf { it in -30..30 } ?: 0
        effect.exponent = gammaExponent(steps)
        if (steps != 0 || initialized) {
            player.setVideoEffects(if (steps == 0) emptyList() else listOf(effect))
            initialized = true
        }
    }

    fun adjust(value: Int) {
        if (failed || steps == value) return
        val wasNeutral = steps == 0
        steps = value.coerceIn(-30, 30)
        prefs.set(key, steps)
        effect.exponent = gammaExponent(steps)
        // The first setVideoEffects must precede prepare. Leave the native path
        // untouched until the first adjustment, retaining the current item and position.
        if (!initialized) {
            val loaded = player.playbackState != Player.STATE_IDLE
            if (loaded) player.stop()
            player.setVideoEffects(listOf(effect))
            initialized = true
            if (loaded) player.prepare()
        } else {
            if (wasNeutral || steps == 0)
                player.setVideoEffects(if (steps == 0) emptyList() else listOf(effect))
            refresh?.cancel()
            if (!player.playWhenReady) refresh = scope.launch {
                delay(120)
                if (player.playWhenReady || player.playbackState != Player.STATE_READY) return@launch
                // Media3 ignores a seek to the current millisecond. Force a fresh
                // paused frame from the buffer, restoring the exact playhead.
                val position = player.currentPosition
                player.seekTo(position + 1)
                player.seekTo(position)
            }
        }
    }

    fun disable() {
        refresh?.cancel()
        failed = true
        prefs.set(key, 0)
        steps = 0
        effect.exponent = 1f
        player.setVideoEffects(emptyList())
    }
}
