@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.app.ActivityManager
import android.content.Context
import androidx.compose.runtime.*
import androidx.media3.exoplayer.DefaultLoadControl
import kotlinx.coroutines.*

internal fun bufferBudgetBytes(heapBytes: Long, lowRam: Boolean): Int {
    val mib = 1024 * 1024
    val ceiling = (if (lowRam) 48 else 192) * mib
    return (heapBytes / (if (lowRam) 4 else 3)).coerceAtMost(ceiling.toLong()).toInt()
}

internal fun playbackBuffer(context: Context): DefaultLoadControl {
    val lowRam = context.getSystemService(ActivityManager::class.java).isLowRamDevice
    val budget = bufferBudgetBytes(Runtime.getRuntime().maxMemory(), lowRam)
    // Reserve room for forward data even with high-bitrate video (about 16 KiB/ms).
    val backMs = (budget / (16 * 1024)).coerceAtMost(12_000)
    // The byte target wins on high-bitrate sources. Keep startup thresholds unchanged.
    return DefaultLoadControl.Builder()
        .setBufferDurationsMsForStreaming(
            120_000,
            150_000,
            DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_MS,
            DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_AFTER_REBUFFER_MS,
        )
        .setTargetBufferBytes(budget)
        .setPrioritizeTimeOverSizeThresholdsForStreaming(false)
        .setBackBuffer(backMs, false)
        .build()
}

// Keep the preview independent of the player's clock and session heartbeats.
internal class SeekBurst(private val scope: CoroutineScope, private val commit: (Long) -> Unit) {
    var target by mutableStateOf<Long?>(null)
        private set

    private var origin = 0L
    private var pending: Job? = null

    fun step(position: Long, duration: Long, delta: Long, keyDown: Boolean = false): Long {
        if (target == null) origin = position
        val next = ((target ?: origin) + delta).coerceIn(0, (duration - 500).coerceAtLeast(0))
        cancel()
        if (next != origin) {
            target = next
            // The first remote repeat can arrive well after 250 ms. Keep a fallback
            // for devices that lose the key-up event when focus changes.
            schedule(if (keyDown) 900 else 250)
        }
        return next - origin
    }

    fun release() {
        if (target != null) schedule(250)
    }

    private fun schedule(delayMs: Long) {
        pending?.cancel()
        pending = scope.launch {
            delay(delayMs)
            pending = null
            val next = target ?: return@launch
            target = null
            commit(next)
        }
    }

    fun cancel() {
        pending?.cancel()
        pending = null
        target = null
    }
}
