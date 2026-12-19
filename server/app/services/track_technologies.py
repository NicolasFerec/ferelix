"""Classify source tracks identically for detail responses and catalogue filters."""


def audio_technologies(codec: str, profile: str | None) -> list[str]:
    profile = (profile or "").casefold()
    if codec in {"eac3", "truehd"} and "dolby atmos" in profile:
        return ["Dolby Atmos"]
    if codec == "dts":
        if "dts:x" in profile:
            return ["DTS:X IMAX" if "imax" in profile else "DTS:X"]
        if profile in {"dts-hd ma", "dts-hd hra", "dts-es", "dts 96/24"}:
            return [profile.upper()]
    return []


def video_technologies(
    dv_profile: int | None,
    codec_tag: str | None,
    profile: str | None,
    hdr10_plus: bool | None,
    color_transfer: str | None,
    bit_depth: int | None,
    color_primaries: str | None,
) -> list[str]:
    tags = []
    if (
        dv_profile is not None
        or (codec_tag or "").lower() in {"dvhe", "dvh1", "dav1", "dva1", "dvav"}
        or "dolby vision" in (profile or "").lower()
    ):
        tags.append("Dolby Vision")
    if hdr10_plus:
        tags.append("HDR10+")
    transfer = (color_transfer or "").lower()
    if transfer in {"arib-std-b67", "hlg"}:
        tags.append("HLG")
    elif not tags and transfer == "smpte2084":
        tags.append("HDR10" if bit_depth == 10 and color_primaries == "bt2020" else "HDR")
    return tags
