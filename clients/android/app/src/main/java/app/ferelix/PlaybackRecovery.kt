@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import androidx.media3.common.C
import androidx.media3.datasource.HttpDataSource
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy
import androidx.media3.exoplayer.upstream.LoadErrorHandlingPolicy
import java.io.IOException

internal fun IOException.httpStatus(): Int? =
    generateSequence<Throwable>(this) { it.cause }
        .mapNotNull {
            when (it) {
                is HttpFailure -> it.status
                is HttpDataSource.InvalidResponseCodeException -> it.responseCode
                else -> null
            }
        }
        .firstOrNull()

internal fun temporaryFailure(status: Int?): Boolean =
    status == null || status == 408 || status == 429 || status >= 500

internal fun lostEncoder(status: Int?, hls: Boolean): Boolean =
    hls && (status == 404 || status == 410)

// Retrying the load in place keeps Media3's sample queues and the HTTP range offset.
// Media3 invokes this policy off the application thread. Never read the player here.
class PlaybackLoadPolicy : DefaultLoadErrorHandlingPolicy(32) {
    @Volatile internal var bufferedHls = false

    override fun getRetryDelayMsFor(info: LoadErrorHandlingPolicy.LoadErrorInfo): Long {
        val standard = super.getRetryDelayMsFor(info)
        if (standard == C.TIME_UNSET) return standard
        val status = info.exception.httpStatus()
        return retryDelay(status, info.errorCount, bufferedHls)
    }

    companion object {
        fun retryDelay(status: Int?, attempt: Int, bufferedHls: Boolean): Long =
            when {
                attempt > 32 -> C.TIME_UNSET
                lostEncoder(status, bufferedHls) -> 1000L
                !temporaryFailure(status) -> C.TIME_UNSET
                else -> (500L * attempt).coerceAtMost(2000L)
            }
    }
}
