@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.view.KeyEvent
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.*
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.*
import java.util.Locale
import kotlinx.serialization.json.*

internal fun Obj.displayMethod(): Int? =
    when {
        str("PlayMethod") == "Transcode" ->
            when (str("TranscodingType")) {
                "audio-only" -> R.string.info_audio_transcode
                "video-only" -> R.string.info_video_transcode
                else -> R.string.info_full_transcode
            }
        str("PlayMethod") == "DirectStream" || str("IsRemuxOnly") == "true" ->
            R.string.info_direct_stream
        str("PlayMethod") == "DirectPlay" -> R.string.info_direct_play
        else -> null
    }

internal fun transcodeReasonLabel(reason: String): Int? =
    when (reason) {
        "ContainerNotSupported" -> R.string.reason_container_not_supported
        "VideoCodecNotSupported" -> R.string.reason_video_codec_not_supported
        "AudioCodecNotSupported" -> R.string.reason_audio_codec_not_supported
        "SubtitleCodecNotSupported" -> R.string.reason_subtitle_codec_not_supported
        "VideoProfileNotSupported" -> R.string.reason_video_profile_not_supported
        "VideoLevelNotSupported" -> R.string.reason_video_level_not_supported
        "VideoResolutionNotSupported" -> R.string.reason_video_resolution_not_supported
        "VideoBitDepthNotSupported" -> R.string.reason_video_bit_depth_not_supported
        "VideoFramerateNotSupported" -> R.string.reason_video_framerate_not_supported
        "VideoBitrateNotSupported" -> R.string.reason_video_bitrate_not_supported
        "VideoRangeNotSupported" -> R.string.reason_video_range_not_supported
        "AudioChannelsNotSupported" -> R.string.reason_audio_channels_not_supported
        "AudioSampleRateNotSupported" -> R.string.reason_audio_sample_rate_not_supported
        "AudioBitrateNotSupported" -> R.string.reason_audio_bitrate_not_supported
        "VideoDisabled" -> R.string.reason_video_disabled
        "AudioTranscodeRequired" -> R.string.reason_audio_transcode_required
        "DirectPlayError" -> R.string.reason_direct_play_error
        "UnknownVideoStreamInfo" -> R.string.reason_unknown_video_stream_info
        "UnknownAudioStreamInfo" -> R.string.reason_unknown_audio_stream_info
        "RequestedResolution" -> R.string.reason_requested_resolution
        else -> null
    }

internal fun formatBitrate(rate: Double): String =
    if (rate >= 1_000_000) String.format(Locale.ROOT, "%.1f Mbps", rate / 1_000_000)
    else String.format(Locale.ROOT, "%.0f Kbps", rate / 1000)

private fun resolution(w: Int?, h: Int?) =
    if (w != null && h != null && w > 0 && h > 0) "${w}x$h" else null

@Composable
private fun Section(title: Int, content: @Composable ColumnScope.() -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            tr(title),
            Modifier.padding(bottom = 4.dp),
            fontSize = 13.sp,
            lineHeight = 17.sp,
            fontWeight = FontWeight.SemiBold,
            color = Color(0xff60a5fa),
        )
        content()
    }
}

@Composable
private fun Field(label: Int, value: String?) {
    if (value.isNullOrBlank()) return
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(tr(label), fontSize = 12.sp, lineHeight = 17.sp, color = Color.White.copy(.7f))
        Text(
            value,
            Modifier.weight(1f),
            fontSize = 12.sp,
            lineHeight = 17.sp,
            color = Color.White,
            fontWeight = FontWeight.Medium,
            textAlign = TextAlign.End,
        )
    }
}

@Composable
internal fun InfoWindow(close: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    val density = LocalDensity.current
    val offset = with(density) { IntOffset(-20.dp.roundToPx(), -60.dp.roundToPx()) }
    Popup(
        alignment = Alignment.BottomEnd,
        offset = offset,
        onDismissRequest = close,
        properties = PopupProperties(focusable = true),
    ) {
        val scroll = rememberScrollState()
        var target by remember { mutableIntStateOf(0) }
        LaunchedEffect(target) {
            scroll.animateScrollTo(target, tween(150))
        }
        val step = with(density) { 64.dp.toPx() }
        Column(
            Modifier.width(320.dp)
                .clip(Corners)
                .background(Color.Black.copy(.90f))
                .border(1.dp, Color.White.copy(.2f), Corners)
                .onPreviewKeyEvent {
                    val event = it.nativeKeyEvent
                    when (event.keyCode) {
                        KeyEvent.KEYCODE_DPAD_UP,
                        KeyEvent.KEYCODE_DPAD_DOWN -> {
                            if (event.action == KeyEvent.ACTION_DOWN)
                                target =
                                    (target +
                                            if (event.keyCode == KeyEvent.KEYCODE_DPAD_DOWN)
                                                step.toInt()
                                            else -step.toInt())
                                        .coerceIn(0, scroll.maxValue)
                            true
                        }
                        KeyEvent.KEYCODE_DPAD_LEFT,
                        KeyEvent.KEYCODE_DPAD_RIGHT -> true
                        else -> false
                    }
                }
        ) {
            Row(
                Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp).height(50.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    tr(R.string.info),
                    Modifier.weight(1f),
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = Color.White,
                )
                val label = tr(R.string.info_close)
                Box(
                    Modifier.size(34.dp)
                        .initialFocus()
                        .semantics { contentDescription = label }
                        .clickable(
                            interactionSource = null,
                            indication = null,
                            role = Role.Button,
                            onClick = close,
                        ),
                    contentAlignment = Alignment.Center,
                ) {
                    Symbol(Glyph.Close, Color.White.copy(.8f), 14.dp)
                }
            }
            Box(Modifier.fillMaxWidth().height(1.dp).background(Color.White.copy(.12f)))
            Column(
                Modifier.fillMaxWidth()
                    .heightIn(max = 400.dp)
                    .drawWithContent {
                        drawContent()
                        val max = scroll.maxValue
                        if (max > 0 && max < Int.MAX_VALUE) {
                            val width = 4.dp.toPx()
                            val thumb = size.height * size.height / (size.height + max)
                            drawRoundRect(
                                Color.White.copy(.35f),
                                Offset(
                                    size.width - width,
                                    (size.height - thumb) * scroll.value / max,
                                ),
                                Size(width, thumb),
                                CornerRadius(width / 2),
                            )
                        }
                    }
                    .verticalScroll(scroll)
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
                content = content,
            )
        }
    }
}

@Composable
private fun SourceFormats(track: Obj, converted: Boolean) {
    val tags = track.technologies()
    if (tags.isEmpty()) return
    Row { TrackBadges(tags, fontSize = 12.sp, lineHeight = 17.sp) }
    if (converted) Text(tr(R.string.source_only), color = Color(0xffffd7a3), fontSize = 11.sp)
}

@Composable
fun PlaybackInfoPanel(session: Playback, close: () -> Unit) {
    InfoWindow(close) {
        val plan = session.plan
        val file = session.file
        val converted = plan?.str("TranscodingType")
        val video = file?.track("video")
        val audio = file?.track("audio", session.audio)
        val format = if (session.waiting) null else session.player.videoFormat
        Section(R.string.info_playback_method) {
            Text(
                plan?.displayMethod()?.let { tr(it) } ?: "-",
                color = Color(0xff10b981),
                fontSize = 12.sp,
                lineHeight = 17.sp,
                fontWeight = FontWeight.SemiBold,
            )
            if (plan?.str("PlayMethod") == "DirectStream" || plan?.str("IsRemuxOnly") == "true")
                Text(tr(R.string.info_remux_only), color = Color.White.copy(.7f), fontSize = 11.sp)
        }
        if (file != null)
            Section(R.string.info_media_information) {
                val original =
                    resolution(
                        video?.int("width") ?: file.int("width"),
                        video?.int("height") ?: file.int("height"),
                    )
                Field(R.string.info_original_resolution, original ?: "-")
                Field(
                    R.string.info_current_resolution,
                    resolution(format?.width, format?.height)?.takeUnless { it == original },
                )
                if (session.duration > 0) Field(R.string.info_duration, clock(session.duration))
                file
                    .num("bitrate")
                    .takeIf { it > 0 }
                    ?.let { Field(R.string.info_bitrate, formatBitrate(it)) }
            }
        if (video != null)
            Section(R.string.info_video) {
                Field(R.string.info_codec, video.str("codec"))
                SourceFormats(video, converted == "full" || converted == "video-only")
                Field(R.string.info_profile, video.str("profile"))
                Field(R.string.info_level, video.int("level")?.takeIf { it > 0 }?.toString())
                video
                    .int("bit_depth")
                    ?.takeIf { it > 0 }
                    ?.let {
                        Field(
                            R.string.info_bit_depth,
                            stringResource(R.string.info_bit_depth_value, it),
                        )
                    }
            }
        if (audio != null)
            Section(R.string.audio) {
                Field(R.string.info_codec, audio.str("codec"))
                SourceFormats(audio, converted == "full" || converted == "audio-only")
                audio
                    .int("channels")
                    ?.takeIf { it > 0 }
                    ?.let {
                        Field(
                            R.string.info_channels,
                            when (it) {
                                1 -> "1.0 (Mono)"
                                2 -> "2.0 (${tr(R.string.info_stereo)})"
                                6 -> "5.1 (${tr(R.string.info_surround)})"
                                8 -> "7.1 (${tr(R.string.info_surround)})"
                                else -> pluralStringResource(R.plurals.info_channels_value, it, it)
                            },
                        )
                    }
                audio
                    .int("sample_rate")
                    ?.takeIf { it > 0 }
                    ?.let { Field(R.string.info_sample_rate, "$it Hz") }
            }
        val reasons =
            (plan?.get("TranscodeReasons") as? JsonArray)
                .orEmpty()
                .mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
                .ifEmpty { listOf(session.reason).filter { it.isNotBlank() } }
        if (reasons.isNotEmpty())
            Section(R.string.info_transcode_reasons) {
                for (reason in reasons) Text(
                    "•  ${transcodeReasonLabel(reason)?.let { tr(it) } ?: reason}",
                    fontSize = 11.sp,
                    color = Color.White.copy(.8f),
                )
            }
        session.jobId?.let {
            Section(R.string.info_transcoding_job) { Field(R.string.info_job_id, it) }
        }
        Section(R.string.info_device) {
            Field(R.string.info_container, plan?.str("Container"))
            Field(R.string.info_decoder, session.decoder)
            Field(R.string.info_codec, format?.sampleMimeType)
            val fps = format?.frameRate?.takeIf { it > 0 } ?: video?.num("fps")?.takeIf { it > 0 }
            fps?.let { Field(R.string.info_fps, "$it fps") }
            Field(R.string.dropped, session.dropped.toString())
            Field(
                R.string.info_output,
                listOfNotNull(session.player.audioFormat?.sampleMimeType, session.output)
                    .filter { it.isNotBlank() }
                    .joinToString(" · "),
            )
            Field(R.string.info_delivery, plan?.str("SubtitleDeliveryMethod"))
        }
    }
}
