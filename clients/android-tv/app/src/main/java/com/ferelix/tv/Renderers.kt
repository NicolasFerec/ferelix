@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package com.ferelix.tv

import android.content.Context
import android.os.Build
import androidx.media3.common.Format
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.ForwardingAudioSink
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector

// API 28 Media3 infers acceleration from codec names and misses Amlogic's software VP8.
internal fun hardwareDecoder(name: String, accelerated: Boolean, sdk: Int): Boolean =
    accelerated && !(sdk < 29 && name.equals("OMX.amlogic.vp8.decoder.sw", ignoreCase = true))

/** Keep actual decoder and passthrough selection aligned with the advertised profile. */
class TvRenderers(context: Context, private val options: Options) :
    DefaultRenderersFactory(context) {
    init {
        setEnableDecoderFallback(true)
        setMediaCodecSelector { mime, secure, tunnelling ->
            MediaCodecSelector.DEFAULT.getDecoderInfos(mime, secure, tunnelling)
                .filter {
                    !mime.startsWith("video/") ||
                        options.enabled("software") ||
                        hardwareDecoder(it.name, it.hardwareAccelerated, Build.VERSION.SDK_INT)
                }
                .sortedByDescending { hardwareDecoder(it.name, it.hardwareAccelerated, Build.VERSION.SDK_INT) }
        }
    }

    override fun buildAudioSink(
        context: Context,
        enableFloatOutput: Boolean,
        enableAudioOutputPlaybackParams: Boolean,
    ): AudioSink {
        val sink =
            super.buildAudioSink(context, enableFloatOutput, enableAudioOutputPlaybackParams)!!
        return object : ForwardingAudioSink(sink) {
            private fun allowed(format: Format): Boolean {
                val key =
                    when (format.sampleMimeType) {
                        "audio/ac3" -> "ac3"
                        "audio/eac3",
                        "audio/eac3-joc" -> "eac3"
                        "audio/true-hd" -> "truehd"
                        "audio/vnd.dts",
                        "audio/vnd.dts.hd",
                        "audio/vnd.dts.uhd" -> "dts"
                        else -> return true
                    }
                return options.enabled("pass:$key")
            }

            override fun supportsFormat(format: Format) =
                allowed(format) && super.supportsFormat(format)

            override fun getFormatSupport(format: Format) =
                if (allowed(format)) super.getFormatSupport(format)
                else AudioSink.SINK_FORMAT_UNSUPPORTED
        }
    }
}
