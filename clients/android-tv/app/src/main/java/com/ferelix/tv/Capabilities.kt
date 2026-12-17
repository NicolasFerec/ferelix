@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package com.ferelix.tv

import android.content.Context
import android.hardware.display.DisplayManager
import android.media.*
import android.media.MediaCodecInfo.CodecProfileLevel as PL
import android.os.Build
import android.view.Display
import android.view.Display.HdrCapabilities as HDR
import androidx.media3.common.Format
import androidx.media3.exoplayer.audio.AudioCapabilities
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import kotlinx.serialization.json.*

val delays = listOf(0, 250, 500, 1000, 2000, -2000, -1000, -500, -250)
val videoTypes =
    mapOf(
        "h264" to "video/avc",
        "hevc" to "video/hevc",
        "av1" to "video/av01",
        "vp9" to "video/x-vnd.on2.vp9",
        "vp8" to "video/x-vnd.on2.vp8",
        "mpeg2video" to "video/mpeg2",
        "mpeg4" to "video/mp4v-es",
        "vc1" to "video/wvc1",
    )
val audioTypes =
    mapOf(
        "aac" to "audio/mp4a-latm",
        "ac3" to "audio/ac3",
        "eac3" to "audio/eac3",
        "truehd" to "audio/true-hd",
        "dts" to "audio/vnd.dts",
        "flac" to "audio/flac",
        "opus" to "audio/opus",
        "vorbis" to "audio/vorbis",
        "mp3" to "audio/mpeg",
    )
val bitstreams =
    mapOf(
        "ac3" to AudioFormat.ENCODING_AC3,
        "eac3" to AudioFormat.ENCODING_E_AC3,
        "truehd" to AudioFormat.ENCODING_DOLBY_TRUEHD,
        "dts" to AudioFormat.ENCODING_DTS,
    )
val hdrTypes =
    mapOf(
        "HDR10" to HDR.HDR_TYPE_HDR10,
        "HLG" to HDR.HDR_TYPE_HLG,
        "HDR10+" to HDR.HDR_TYPE_HDR10_PLUS,
        "Dolby Vision" to HDR.HDR_TYPE_DOLBY_VISION,
    )
val Obj.index
    get() = int("stream_index") ?: -1

fun Obj.track(kind: String, index: Int? = int("default_${kind}_stream_index")): Obj? {
    val tracks = list("${kind}_tracks")
    return if (index != null) tracks.find { it.index == index }
    else tracks.firstOrNull { it.str("is_default") == "true" } ?: tracks.firstOrNull()
}

fun Obj.label() =
    listOf(
            str("effective_language")
                .ifBlank { str("language") }
                .let { code ->
                    if (code.isBlank() || code == "und") ""
                    else
                        java.util.Locale.forLanguageTag(code)
                            .displayLanguage
                            .ifBlank { code }
                            .replaceFirstChar { it.titlecase() }
                },
            str("title"),
            str("codec").uppercase(),
            int("channels")?.let { "$it ch" }.orEmpty(),
        )
        .filter { it.isNotBlank() }
        .joinToString(" · ")

class Options(context: Context) {
    val prefs = context.getSharedPreferences("playback", Context.MODE_PRIVATE)

    fun enabled(key: String) = prefs.getBoolean(key, true)

    fun choice(key: String) = prefs.getInt(key, 0)

    fun set(key: String, value: Boolean) = prefs.edit().putBoolean(key, value).apply()

    fun set(key: String, value: Int) = prefs.edit().putInt(key, value).apply()
}

fun profile(track: Obj): Int? {
    val name = track.str("profile").lowercase()
    val ten =
        (track.int("bit_depth") ?: 8) > 8 ||
            "10" in name ||
            track.str("pixel_format").contains("10")
    return when (track.str("codec")) {
        "h264" ->
            when {
                "high 10" in name || ten -> PL.AVCProfileHigh10
                "high" in name -> PL.AVCProfileHigh
                "baseline" in name -> PL.AVCProfileBaseline
                "main" in name -> PL.AVCProfileMain
                else -> null
            }
        "hevc" -> if (ten) PL.HEVCProfileMain10 else PL.HEVCProfileMain
        "vp9" ->
            when {
                "3" in name -> PL.VP9Profile3
                ten || "2" in name -> PL.VP9Profile2
                "1" in name -> PL.VP9Profile1
                else -> PL.VP9Profile0
            }
        "av1" -> if (ten) PL.AV1ProfileMain10 else PL.AV1ProfileMain8
        else -> null
    }
}

// ffprobe level identifiers are not Android's bit flags.
fun level(codec: String, raw: Int): Int? {
    val levels =
        when (codec) {
            "h264" ->
                listOf(
                    10,
                    9,
                    11,
                    12,
                    13,
                    20,
                    21,
                    22,
                    30,
                    31,
                    32,
                    40,
                    41,
                    42,
                    50,
                    51,
                    52,
                    60,
                    61,
                    62,
                )
            "hevc" -> listOf(30, 60, 63, 90, 93, 120, 123, 150, 153, 156, 180, 183, 186)
            "vp9" -> listOf(10, 11, 20, 21, 30, 31, 40, 41, 50, 51, 52, 60, 61, 62)
            "av1" -> (0..23).toList()
            else -> return null
        }
    val i = levels.indexOf(raw)
    return if (i < 0) null else 1 shl (if (codec == "hevc") 2 * i else i)
}

class Capabilities(private val context: Context, val prefs: Options) {
    private val codecs =
        MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.filter {
            !it.isEncoder && (Build.VERSION.SDK_INT < 29 || !it.isAlias)
        }

    // Android 9 lacks the platform hardware flag. Use the same classification as TvRenderers.
    private val MediaCodecInfo.hardware: Boolean
        get() {
            if (Build.VERSION.SDK_INT >= 29) return isHardwareAccelerated
            return supportedTypes.any { mime ->
                runCatching {
                        MediaCodecSelector.DEFAULT.getDecoderInfos(mime, false, false).any {
                            it.name == name &&
                                hardwareDecoder(
                                    it.name,
                                    it.hardwareAccelerated,
                                    Build.VERSION.SDK_INT,
                                )
                        }
                    }
                    .getOrDefault(false)
            }
        }

    private fun decoders(mime: String) =
        codecs.filter { mime in it.supportedTypes }.sortedByDescending { it.hardware }

    @Suppress("DEPRECATION")
    private fun hdr(): Set<Int> {
        val display =
            context.getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
                ?: return emptySet()
        return if (Build.VERSION.SDK_INT >= 34) display.mode.supportedHdrTypes.toSet()
        else display.hdrCapabilities.supportedHdrTypes.toSet()
    }

    fun report() = buildString {
        appendLine("${Build.MANUFACTURER} ${Build.MODEL} · API ${Build.VERSION.SDK_INT}")
        appendLine(hdrTypes.filterValues { it in hdr() }.keys.joinToString().ifEmpty { "SDR" })
        for ((key, mime) in videoTypes + audioTypes + ("DV" to "video/dolby-vision")) {
            for (codec in decoders(mime)) {
                append("$key · ${codec.name} · ${if(codec.hardware)"HW" else "SW"}")
                runCatching {
                    val caps = codec.getCapabilitiesForType(mime)
                    caps.videoCapabilities?.let { v ->
                        for ((w, h) in listOf(1920 to 1080, 3840 to 2160)) if (
                            v.isSizeSupported(w, h)
                        )
                            append(
                                " · ${h}p ≤ ${v.getSupportedFrameRatesFor(w,h).upper.toInt()} fps"
                            )
                    }
                    val profiles =
                        caps.profileLevels
                            .groupBy { it.profile }
                            .map { (number, entries) ->
                                val name =
                                    when (key) {
                                        "h264" ->
                                            mapOf(
                                                1 to "Baseline",
                                                2 to "Main",
                                                8 to "High",
                                                16 to "High 10",
                                            )[number]
                                        "hevc" ->
                                            mapOf(
                                                1 to "Main",
                                                2 to "Main 10",
                                                4096 to "Main 10 HDR10",
                                                8192 to "Main 10 HDR10+",
                                            )[number]
                                        "av1" ->
                                            mapOf(
                                                1 to "Main 8",
                                                2 to "Main 10",
                                                4096 to "HDR10",
                                                8192 to "HDR10+",
                                            )[number]
                                        else -> null
                                    } ?: "P$number"
                                val raw = entries.maxOf { it.level }
                                val cap =
                                    if (key == "hevc" && raw and 0x2AAAAAAA != 0) raw shr 1 else raw
                                val max = (0..186).firstOrNull { level(key, it) == cap }
                                if (max == null) name
                                else
                                    "$name · L${when(key){"hevc"->max/30.0
"av1"->2+max/4+max%4/10.0
else->max/10.0}}"
                            }
                    if (profiles.isNotEmpty()) append(" · " + profiles.joinToString())
                }
                appendLine()
            }
        }
    }

    var videoReason = "VideoCodecNotSupported"

    private fun supportsVideo(track: Obj): Boolean {
        val codec = track.str("codec")
        if (!prefs.enabled(codec)) return false
        videoReason = "VideoBitDepthNotSupported"
        if (
            track.num("bit_depth") > 10 ||
                Regex("422|444").containsMatchIn(track.str("pixel_format"))
        )
            return false
        videoReason = "UnknownVideoStreamInfo"
        val w = track.int("width") ?: return false
        val h = track.int("height") ?: return false
        videoReason = "VideoRangeNotSupported"
        val displays = hdr()
        fun supports(type: String) = prefs.enabled(type) && hdrTypes[type] in displays
        val dv = track.int("dv_profile")
        val tag = track.str("codec_tag")
        if (dv == null && tag in setOf("dvhe", "dvh1")) return false
        val dvProfile =
            when (dv) {
                5 -> PL.DolbyVisionProfileDvheStn
                7 -> PL.DolbyVisionProfileDvheDtb
                8 -> PL.DolbyVisionProfileDvheSt
                else -> null
            }
        val nativeDv =
            dvProfile != null &&
                supports("Dolby Vision") &&
                decoders("video/dolby-vision").any { d ->
                    runCatching {
                            d.getCapabilitiesForType("video/dolby-vision").profileLevels.any {
                                it.profile == dvProfile
                            }
                        }
                        .getOrDefault(false)
                }
        if (!nativeDv) {
            if (dv != null && track.int("dv_compatibility") !in setOf(1, 2, 4, 6)) return false
            when (track.str("color_transfer")) {
                "smpte2084" ->
                    if (
                        !supports("HDR10") &&
                            !(track.str("hdr10_plus") == "true" && supports("HDR10+"))
                    )
                        return false
                "arib-std-b67",
                "hlg" -> if (!supports("HLG")) return false
                else ->
                    if (
                        track.str("color_primaries") == "bt2020" &&
                            track.str("color_transfer") in setOf("", "unknown")
                    )
                        return false
            }
        }
        videoReason = "VideoProfileNotSupported"
        val mime = if (nativeDv) "video/dolby-vision" else videoTypes[codec] ?: return false
        if (decoders(mime).isEmpty()) {
            videoReason = "VideoCodecNotSupported"
            return false
        }
        val format =
            MediaFormat.createVideoFormat(mime, w, h).apply {
                when (track.str("color_transfer")) {
                    "smpte2084" ->
                        setInteger(
                            MediaFormat.KEY_COLOR_TRANSFER,
                            MediaFormat.COLOR_TRANSFER_ST2084,
                        )
                    "arib-std-b67",
                    "hlg" ->
                        setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_HLG)
                }
                (if (nativeDv) dvProfile else profile(track))?.let {
                    setInteger(MediaFormat.KEY_PROFILE, it)
                }
                if (!nativeDv)
                    track
                        .int("level")
                        ?.let { level(codec, it) }
                        ?.let { setInteger(MediaFormat.KEY_LEVEL, it) }
                track
                    .int("bitrate")
                    ?.takeIf { it > 0 }
                    ?.let { setInteger(MediaFormat.KEY_BIT_RATE, it) }
            }
        val fps = track.num("fps")
        return decoders(mime).any { d ->
            (prefs.enabled("software") || d.hardware) &&
                runCatching {
                        val caps = d.getCapabilitiesForType(mime)
                        val sizes = caps.videoCapabilities ?: return@runCatching false
                        when {
                            !sizes.isSizeSupported(w, h) -> {
                                videoReason = "VideoResolutionNotSupported"
                                false
                            }
                            fps > 0 && !sizes.areSizeAndRateSupported(w, h, fps) -> {
                                videoReason = "VideoFramerateNotSupported"
                                false
                            }
                            else -> caps.isFormatSupported(format)
                        }
                    }
                    .getOrDefault(false)
        }
    }

    fun pass(track: Obj): Boolean {
        val key = track.str("codec")
        val encoding = bitstreams[key] ?: return false
        if (!prefs.enabled("pass:$key")) return false
        val mask =
            when (track.int("channels")) {
                2 -> AudioFormat.CHANNEL_OUT_STEREO
                6 -> AudioFormat.CHANNEL_OUT_5POINT1
                8 -> AudioFormat.CHANNEL_OUT_7POINT1_SURROUND
                else -> return false
            }
        return runCatching {
                val format =
                    AudioFormat.Builder()
                        .setEncoding(encoding)
                        .setSampleRate(track.int("sample_rate") ?: 48000)
                        .setChannelMask(mask)
                        .build()
                val attr =
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE)
                        .build()
                if (Build.VERSION.SDK_INT >= 33)
                    AudioManager.getDirectPlaybackSupport(format, attr) and
                        AudioManager.DIRECT_PLAYBACK_BITSTREAM_SUPPORTED != 0
                else if (Build.VERSION.SDK_INT >= 29)
                    @Suppress("DEPRECATION") AudioTrack.isDirectPlaybackSupported(format, attr)
                else {
                    val mediaAttributes = androidx.media3.common.AudioAttributes.DEFAULT
                    val mediaFormat =
                        Format.Builder()
                            .setSampleMimeType(audioTypes.getValue(key))
                            .setChannelCount(track.int("channels")!!)
                            .setSampleRate(format.sampleRate)
                            .build()
                    AudioCapabilities.getCapabilities(context, mediaAttributes, null, emptyList())
                        .isPassthroughPlaybackSupported(mediaFormat, mediaAttributes)
                }
            }
            .getOrDefault(false)
    }

    internal fun supportsAudio(track: Obj): Boolean {
        val key = track.str("codec")
        val mime = audioTypes[key] ?: return false
        if (!prefs.enabled(key)) return false
        if (pass(track)) return true
        val format =
            MediaFormat.createAudioFormat(
                mime,
                track.int("sample_rate") ?: 48000,
                track.int("channels") ?: 2,
            )
        return decoders(mime).any {
            runCatching { it.getCapabilitiesForType(mime).isFormatSupported(format) }
                .getOrDefault(false)
        }
    }

    // A fallback must itself be decodable. Cap server output with a size/rate pair
    // supported by a single AVC decoder rather than combining independent maxima.
    private fun outputCaps(track: Obj?, maxMbps: Int): JsonArray {
        val fps = track?.num("fps")?.takeIf { it > 0 } ?: 30.0
        val supported =
            decoders("video/avc")
                .filter { prefs.enabled("software") || it.hardware }
                .mapNotNull {
                    runCatching { it.getCapabilitiesForType("video/avc").videoCapabilities }
                        .getOrNull()
                }
        return transcodeCaps(fps, maxMbps) { w, h, rate ->
            supported.any { it.areSizeAndRateSupported(w, h, rate) }
        }
    }

    fun request(file: Obj, audio: Int?, sub: Int?, height: Int, stage: Int): Obj {
        val v = file.track("video")
        val a = file.track("audio", audio)
        val maxMbps = listOf(0, 10, 20, 40, 80)[prefs.choice("rate")]
        val video = v?.str("codec") ?: ""
        val audioCodec = a?.str("codec") ?: ""
        videoReason = "VideoCodecNotSupported"
        val overLimit = maxMbps > 0 && file.num("bitrate") > maxMbps * 1e6
        val videoOk = v != null && supportsVideo(v) && !overLimit
        if (overLimit) videoReason = "VideoBitrateNotSupported"
        val audioOk = a == null || supportsAudio(a)
        val ext = file.str("file_extension").removePrefix(".").lowercase()
        val mode = prefs.choice("subs")
        val embedded = ext == "mkv" && stage == 0
        val subs = buildJsonArray {
            for (codec in
                listOf(
                    "ass",
                    "ssa",
                    "subrip",
                    "srt",
                    "webvtt",
                    "mov_text",
                    "hdmv_pgs_subtitle",
                    "dvd_subtitle",
                )) {
                if (mode == 2) add(json("Format" to codec, "Method" to "Encode"))
                else {
                    if (
                        embedded &&
                            mode == 0 &&
                            codec != "mov_text" &&
                            (prefs.choice("delay") == 0 ||
                                codec in setOf("hdmv_pgs_subtitle", "dvd_subtitle"))
                    )
                        add(json("Format" to codec, "Method" to "Embed"))
                    if (mode == 0 && codec in listOf("ass", "ssa"))
                        add(json("Format" to codec, "Method" to "Original"))
                }
            }
        }
        fun pair(container: String, vc: String, ac: String) =
            json(
                "Type" to "Video",
                "Container" to container,
                "VideoCodec" to vc,
                "AudioCodec" to ac,
            )
        val profile =
            json(
                "Name" to "Ferelix TV",
                "Id" to "android-tv",
                "SelectEmbeddedAudio" to (ext in listOf("mkv", "mp4", "webm", "m4v")),
                "DirectPlayProfiles" to
                    JsonArray(listOf(pair("mkv,webm,mp4,m4v,mov,ts,m2ts", video, audioCodec))),
                "HlsProfiles" to
                    JsonArray(
                        listOf(pair("mp4", video, "$audioCodec,aac"), pair("mp4", "h264", "aac"))
                    ),
                "CodecProfiles" to
                    if (videoOk && stage < 3 && height == 0) JsonArray(emptyList())
                    else outputCaps(v, maxMbps),
                "SubtitleProfiles" to subs,
            )
        return json(
            "DeviceProfile" to profile,
            "EnableDirectPlay" to (stage == 0),
            "AllowVideoStreamCopy" to (videoOk && stage < 3),
            "AllowAudioStreamCopy" to (audioOk && stage < 2),
            "VideoStreamIndex" to v?.index,
            "AudioStreamIndex" to a?.index,
            "SubtitleStreamIndex" to (sub ?: -1),
            "RequestedResolution" to
                if (height > 0) json("height" to height, "width" to height * 16 / 9) else null,
        )
    }
}

internal fun transcodeCaps(
    fps: Double,
    maxMbps: Int,
    supports: (Int, Int, Double) -> Boolean,
): JsonArray {
    val sizes = listOf(3840 to 2160, 2560 to 1440, 1920 to 1080, 1280 to 720, 854 to 480)
    val limits = mutableMapOf<String, Number>()
    val rate = minOf(fps, 60.0)
    val target = sizes.firstOrNull { (w, h) ->
        supports(w, h, rate)
    }
    if (target != null) {
        limits["Width"] = target.first
        limits["Height"] = target.second
        limits["VideoFramerate"] = rate
    }
    if (maxMbps > 0) limits["VideoBitrate"] = maxMbps * 1000000
    val conditions = limits.map { (key, value) ->
        json(
            "Condition" to "LessThanEqual",
            "Property" to key,
            "Value" to value.toString(),
            "IsRequired" to true,
        )
    }
    return JsonArray(
        listOf(json("Type" to "Video", "Codec" to "h264", "Conditions" to JsonArray(conditions)))
    )
}
