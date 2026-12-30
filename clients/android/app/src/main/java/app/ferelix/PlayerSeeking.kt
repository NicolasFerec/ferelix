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

internal const val REWIND_MS = 30_000

internal fun localHlsRewind(target: Long, position: Long, offset: Long): Boolean =
    target >= offset && target <= position && position - target <= REWIND_MS

// Media3 snapshots the back buffer when the player is built. Keep history in RAM
// only if it fits in a third of the allocator, leaving room for VBR and loading ahead.
internal fun ramRewindMs(budget: Int, bitrate: Double): Int =
    if (bitrate > 0 && bitrate * (REWIND_MS / 1000.0) / 8 <= budget / 3) REWIND_MS else 0

internal fun playbackBuffer(context: Context, bitrate: Double): Pair<DefaultLoadControl, Boolean> {
    val lowRam = context.getSystemService(ActivityManager::class.java).isLowRamDevice
    val budget = bufferBudgetBytes(Runtime.getRuntime().maxMemory(), lowRam)
    val history = ramRewindMs(budget, bitrate)
    // Keep the byte ceiling even on 4K. Prioritizing a 120s duration can exhaust the heap.
    return DefaultLoadControl.Builder()
        .setBufferDurationsMsForStreaming(
            120_000,
            150_000,
            DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_MS,
            DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_AFTER_REBUFFER_MS,
        )
        .setTargetBufferBytes(budget)
        .setPrioritizeTimeOverSizeThresholdsForStreaming(false)
        .setBackBuffer(history, history > 0)
        .build() to (history == 0)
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
