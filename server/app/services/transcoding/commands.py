"""FFmpeg HLS command construction."""

from dataclasses import dataclass

from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice, normalize_video_codec
from app.services.transcoding.hdr import HDR_SAMPLES, HDR_TRANSFERS, SDR_TAGS, HdrPipeline, software_tonemap


@dataclass(slots=True)
class HlsCommandOptions:
    """Inputs required to build a transcoding command."""

    input_path: str
    playlist_path: str
    segment_pattern: str
    source_video_codec: str | None = None
    source_pixel_format: str | None = None
    source_color_transfer: str | None = None
    video_codec: str = "h264"
    audio_codec: str = "aac"
    video_bitrate: int | None = None
    audio_bitrate: int | None = None
    max_width: int | None = None
    max_height: int | None = None
    max_frame_rate: float | None = None
    segment_duration: int = 6
    video_stream_index: int | None = None
    audio_stream_index: int | None = None
    subtitle_stream_index: int | None = None
    subtitle_filter_index: int = 0
    is_image_subtitle: bool = False
    start_time: float | None = None
    hls_segment_type: str = "mpegts"
    real_frame_rate: float | None = None
    width: int | None = None
    height: int | None = None
    profile: str | None = None
    depth: int | None = None
    duration: float | None = None
    audio_offset: float = 0


class HlsCommandBuilder:
    """Build ffmpeg commands for generated HLS playback."""

    def __init__(self, ffmpeg_path: str, hw_accel: HardwareAcceleration):
        self.ffmpeg_path = ffmpeg_path
        self.hw_accel = hw_accel

    def build_remux(
        self,
        input_path: str,
        playlist_path: str,
        segment_pattern: str,
        segment_duration: int = 6,
        audio_stream_index: int | None = None,
        video_stream_index: int | None = None,
        source_video_codec: str | None = None,
        start_time: float | None = None,
        hls_segment_type: str = "mpegts",
    ) -> list[str]:
        """Build an HLS remux command with stream copy."""
        cmd = [self.ffmpeg_path, "-hide_banner", "-y", "-stats_period", "0.1"]
        self._append_seek_and_input(cmd, input_path, start_time)

        self._append_default_maps(cmd, audio_stream_index, video_stream_index)
        if hls_segment_type == "fmp4" and source_video_codec in {"hevc", "h265"}:
            cmd.extend(["-tag:v", "hvc1"])

        cmd.extend(self._output_sanitizing_args())
        cmd.extend(["-c", "copy", "-copyts", "-start_at_zero", "-avoid_negative_ts", "make_zero"])
        cmd.extend(
            self._hls_args(
                segment_duration,
                segment_pattern,
                playlist_path,
                independent_segments=False,
                segment_type=hls_segment_type,
            )
        )
        return cmd

    def build_transcode(self, options: HlsCommandOptions) -> list[str]:
        """Build an HLS command that can transcode video, audio, or both."""
        cmd = [self.ffmpeg_path, "-hide_banner", "-y", "-stats_period", "0.1"]

        source = normalize_video_codec(options.source_video_codec)
        hdr_transfer = self._hdr_transfer(options, source)
        active_device, encoder, encoder_args = self.hw_accel.select_encoder(
            options.video_codec, source=source, hdr_transfer=hdr_transfer
        )
        pipeline = active_device.hdr.get((source, hdr_transfer)) if active_device and hdr_transfer else None
        hardware_decode = pipeline is not None or self._should_hardware_decode(active_device, options, encoder)
        input_args = (
            list(pipeline.input_args) if pipeline else self.hardware_decode_args(active_device, hardware_decode)
        )
        seek = (options.start_time or 0) + min(0, options.audio_offset)
        self._append_seek_and_input(cmd, options.input_path, seek, input_args=input_args)

        cmd.extend(self._output_sanitizing_args())
        cmd.extend(["-c:v", encoder])
        output_codec = options.source_video_codec if encoder == "copy" else options.video_codec
        if options.hls_segment_type == "fmp4" and output_codec in {"hevc", "h265"}:
            cmd.extend(["-tag:v", "hvc1"])
        if self._needs_tonemap(options):
            cmd.extend(SDR_TAGS)
        if encoder != "copy":
            cmd.extend(encoder_args)
            cmd.extend(self._pixel_format_args(encoder, hardware_decode, pipeline))
            output_fps = options.real_frame_rate
            if options.max_frame_rate:
                output_fps = min(output_fps, options.max_frame_rate) if output_fps else options.max_frame_rate
                cmd.extend(["-r", str(output_fps)])
            cmd.extend(self._keyframe_args(encoder, options.segment_duration, output_fps))

        cmd.extend(["-c:a", options.audio_codec])
        if options.audio_codec == "aac":
            cmd.extend(["-profile:a", "aac_low", "-ar", "48000", "-ac", "2"])
        if options.audio_bitrate and options.audio_codec != "copy":
            cmd.extend(["-b:a", str(options.audio_bitrate)])

        if options.video_bitrate and encoder != "copy":
            cmd.extend([
                "-b:v",
                str(options.video_bitrate),
                "-maxrate",
                str(int(options.video_bitrate * 1.2)),
                "-bufsize",
                str(options.video_bitrate * 2),
            ])
        elif "nvenc" in encoder:
            # NVENC defaults to 2 Mb/s, which destroys detail at 4K. In Auto
            # mode target visual quality; explicit bitrate requests still win.
            cmd.extend(["-rc", "vbr", "-cq", "19", "-b:v", "0"])
        elif encoder == "libx264":
            cmd.extend(["-crf", "18"])

        vf_filters = self._video_filters(options, encoder, hardware_decode, pipeline)
        if options.subtitle_stream_index is not None and encoder != "copy":
            self._append_subtitle_filters(cmd, options, encoder, vf_filters)
        else:
            self._append_default_maps(cmd, options.audio_stream_index, options.video_stream_index)
            if vf_filters and encoder != "copy":
                cmd.extend(["-vf", ",".join(vf_filters)])

        if options.audio_offset > 0:
            cmd.extend(["-af", f"atrim=start={(options.start_time or 0) + options.audio_offset:.6f}"])
        cmd.extend(["-copyts", "-start_at_zero", "-avoid_negative_ts", "disabled"])
        cmd.extend(
            self._hls_args(
                options.segment_duration,
                options.segment_pattern,
                options.playlist_path,
                independent_segments=encoder != "copy",
                segment_type=options.hls_segment_type,
            )
        )
        return cmd

    def _keyframe_args(self, encoder: str, segment_duration: int, real_frame_rate: float | None) -> list[str]:
        gop_args = self._gop_args(segment_duration, real_frame_rate)
        if self._uses_gop_for_hls_keyframes(encoder):
            return gop_args

        args = ["-force_key_frames", f"expr:gte(t,n_forced*{segment_duration})"]
        if encoder == "libx264":
            args.extend(["-sc_threshold:v:0", "0"])
        return args

    def _gop_args(self, segment_duration: int, real_frame_rate: float | None) -> list[str]:
        if not real_frame_rate or real_frame_rate <= 0:
            return []
        gop_size = max(1, int(segment_duration * real_frame_rate + 0.9999))
        return ["-g:v:0", str(gop_size), "-keyint_min:v:0", str(gop_size)]

    def _uses_gop_for_hls_keyframes(self, encoder: str) -> bool:
        return encoder in {
            "h264_nvenc",
            "hevc_nvenc",
            "av1_nvenc",
            "h264_qsv",
            "hevc_qsv",
            "av1_qsv",
            "h264_amf",
            "hevc_amf",
            "av1_amf",
            "libsvtav1",
        }

    def _output_sanitizing_args(self) -> list[str]:
        return ["-map_metadata", "-1", "-map_chapters", "-1"]

    def _append_subtitle_filters(
        self,
        cmd: list[str],
        options: HlsCommandOptions,
        encoder: str,
        vf_filters: list[str],
    ) -> None:
        if options.is_image_subtitle:
            software_filters = self._video_filters(options, "libx264", False)
            # Composite at the source resolution so bitmap subtitle positions stay
            # aligned, then resize the entire frame and upload it for VAAPI.
            # Bitmap palettes are SDR. Convert the source before overlay reduces
            # it to 8 bits, keeping the subtitle whites out of the tone mapper.
            before_overlay = ""
            if self._needs_tonemap(options) and options.source_color_transfer:
                tone_map = software_tonemap(options.source_color_transfer)
                software_filters.remove(tone_map)
                before_overlay = f"{tone_map}[sdr];[sdr]"
            output_filter = ",".join(["overlay", *software_filters])
            if "vaapi" in encoder:
                output_filter += ",format=nv12,hwupload"
            video_input = f"0:{options.video_stream_index}" if options.video_stream_index is not None else "0:V:0"
            cmd.extend([
                "-filter_complex",
                f"[{video_input}]{before_overlay}[0:{options.subtitle_stream_index}]{output_filter}[vout]",
                "-map",
                "[vout]",
            ])
            self._append_audio_map(cmd, options.audio_stream_index)
            return

        # The filter counts subtitle tracks, whereas -map uses absolute stream indices.
        filename = escape_filter_filename(options.input_path)
        subtitle_filter = f"subtitles=filename={filename}:stream_index={options.subtitle_filter_index}"
        if "vaapi" in encoder:
            vf_filters.insert(vf_filters.index("format=nv12"), subtitle_filter)
        else:
            vf_filters.append(subtitle_filter)

        self._append_default_maps(cmd, options.audio_stream_index, options.video_stream_index)
        cmd.extend(["-vf", ",".join(vf_filters)])

    @staticmethod
    def _pixel_format_args(encoder: str, hardware_decode: bool, pipeline: HdrPipeline | None) -> list[str]:
        if pipeline:
            return ["-pix_fmt", pipeline.pixel_format]
        if hardware_decode and "nvenc" in encoder:
            return ["-pix_fmt", "cuda"]
        if hardware_decode and "qsv" in encoder:
            return ["-pix_fmt", "qsv"]
        if "amf" in encoder:
            return ["-pix_fmt", "nv12"]
        if "vaapi" in encoder:
            return []
        return ["-pix_fmt", "yuv420p"]

    @staticmethod
    def _dimensions(options: HlsCommandOptions) -> str | None:
        if not (options.max_width or options.max_height) or options.video_codec == "copy":
            return None
        ratio = "1"
        if options.max_width:
            ratio = f"min({ratio},{options.max_width}/(iw*sar))"
        if options.max_height:
            ratio = f"min({ratio},{options.max_height}/ih)"
        # Round both dimensions down from the same display-aspect factor.
        return f"w='max(2,trunc(iw*sar*{ratio}/2)*2)':h='max(2,trunc(ih*{ratio}/2)*2)'"

    def _video_filters(
        self, options: HlsCommandOptions, encoder: str, hardware_decode: bool, pipeline: HdrPipeline | None = None
    ) -> list[str]:
        dimensions = self._dimensions(options)
        filters: list[str] = [f"trim=start={options.start_time}"] if options.audio_offset < 0 else []
        if pipeline:
            return [*filters, pipeline.video_filter(dimensions)]
        if self._needs_tonemap(options) and options.source_color_transfer:
            filters.append(software_tonemap(options.source_color_transfer))

        scale, fmt = "scale", ""
        if hardware_decode and "amf" in encoder:
            pixel = (
                "p010le" if options.depth == 10 or options.source_pixel_format in {"p010le", "yuv420p10le"} else "nv12"
            )
            filters.extend(["hwdownload", f"format={pixel}"])
        elif "vaapi" in encoder:
            if not hardware_decode:
                filters.extend(["format=nv12", "hwupload"])
            scale, fmt = "scale_vaapi", "format=nv12"
        elif hardware_decode and "nvenc" in encoder:
            scale, fmt = "scale_cuda", "format=yuv420p"
        elif hardware_decode and "qsv" in encoder:
            scale, fmt = "scale_qsv", "format=nv12"

        if dimensions:
            args = f"{dimensions}:{fmt}" if fmt else dimensions
            filters.extend([f"{scale}={args}", "setsar=1"])
        elif hardware_decode and fmt and encoder not in {"hevc_vaapi", "av1_vaapi"}:
            filters.append(f"{scale}={fmt}")
        return filters

    @staticmethod
    def _hdr_transfer(options: HlsCommandOptions, source: str) -> str | None:
        # Only use a graph for the exact input and output formats tested.
        if (
            source in HDR_SAMPLES
            and options.video_codec == "h264"
            and options.subtitle_stream_index is None
            and options.source_pixel_format in {"yuv420p10le", "p010le"}
            and options.source_color_transfer in HDR_TRANSFERS
        ):
            return options.source_color_transfer
        return None

    def _should_hardware_decode(
        self,
        active_device: HardwareDevice | None,
        options: HlsCommandOptions,
        encoder: str,
    ) -> bool:
        if not active_device or options.video_codec == "copy" or options.subtitle_stream_index is not None:
            return False

        source_codec = normalize_video_codec(options.source_video_codec)
        if source_codec not in active_device.decoders:
            return False

        if self._needs_tonemap(options):
            return False
        return (active_device.type, encoder.rsplit("_", maxsplit=1)[-1]) in {
            ("vaapi", "vaapi"),
            ("nvidia", "nvenc"),
            ("qsv", "qsv"),
            ("amf", "amf"),
        }

    @staticmethod
    def _needs_tonemap(options: HlsCommandOptions) -> bool:
        return options.video_codec != "copy" and options.source_color_transfer in HDR_TRANSFERS

    @staticmethod
    def hardware_decode_args(active_device: HardwareDevice | None, hardware_decode: bool) -> list[str]:
        if not active_device:
            return []
        args: list[str] = []
        if active_device.type == "vaapi" and active_device.path:
            args.extend(["-vaapi_device", active_device.path])
        if active_device.type == "qsv" and active_device.path:
            args.extend(["-qsv_device", active_device.path])
        if not hardware_decode:
            return args
        if active_device.type == "amf":
            # Use system-memory frames for scaling and the AMF encoder.
            return [
                "-init_hw_device",
                "d3d11va=amd:,vendor_id=0x1002",
                "-hwaccel",
                "d3d11va",
                "-hwaccel_device",
                "amd",
                "-hwaccel_output_format",
                "d3d11",
            ]
        backend = "cuda" if active_device.type == "nvidia" else active_device.type
        args.extend(["-hwaccel", backend, "-hwaccel_output_format", backend])
        if backend == "cuda" and active_device.index is not None:
            args.extend(["-hwaccel_device", str(active_device.index)])
        return args

    def _append_default_maps(
        self, cmd: list[str], audio_stream_index: int | None, video_stream_index: int | None = None
    ) -> None:
        cmd.extend(["-map", f"0:{video_stream_index}" if video_stream_index is not None else "0:V:0"])
        self._append_audio_map(cmd, audio_stream_index)

    def _append_audio_map(self, cmd: list[str], audio_stream_index: int | None) -> None:
        if audio_stream_index is not None:
            cmd.extend(["-map", f"0:{audio_stream_index}"])
        else:
            cmd.extend(["-map", "0:a:0?"])

    def _append_seek_and_input(
        self,
        cmd: list[str],
        input_path: str,
        start_time: float | None,
        input_args: list[str] | None = None,
    ) -> None:
        if start_time and start_time > 0:
            cmd.extend(["-ss", str(start_time)])
        if input_args:
            cmd.extend(input_args)
        cmd.extend(["-i", input_path])

    def _hls_args(
        self,
        segment_duration: int,
        segment_pattern: str,
        playlist_path: str,
        independent_segments: bool,
        segment_type: str = "mpegts",
    ) -> list[str]:
        args = [
            "-max_muxing_queue_size",
            "2048",
            "-f",
            "hls",
            "-max_delay",
            "5000000",
            "-hls_time",
            str(segment_duration),
            "-hls_playlist_type",
            "event",
            "-hls_list_size",
            "0",
            "-hls_segment_type",
            segment_type,
        ]
        if segment_type == "fmp4":
            args.extend(["-hls_fmp4_init_filename", "init.mp4"])
            args.extend(["-hls_segment_options", "movflags=+frag_discont"])
        elif independent_segments:
            # Keep the inner TS muxer from shifting the entire timeline by
            # the encoder's B-frame delay. A replacement restarts TS counters.
            args.extend(["-hls_segment_options", "avoid_negative_ts=disabled:mpegts_flags=+initial_discontinuity"])
        hls_flags = ["temp_file"]
        if independent_segments:
            hls_flags.append("independent_segments")
        args.extend(["-hls_flags", "+".join(hls_flags)])
        args.extend([
            "-hls_segment_filename",
            segment_pattern,
            "-start_number",
            "0",
            "-hls_allow_cache",
            "1",
            playlist_path,
        ])
        return args


def escape_filter_filename(filename: str) -> str:
    """Escape both FFmpeg's option parser and the enclosing filtergraph parser."""
    option = "".join("\\" + char if char in "\\':" else char for char in filename)
    return "".join("\\" + char if char in "\\'[],;" else char for char in option)
