package app.ferelix

import java.math.RoundingMode
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.roundToLong
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

// Keep the display rules in sync with playerUi.ts and PlaybackTrackOptions.vue.
private fun parts(vararg values: String?) =
    values.filterNot { it.isNullOrBlank() }.joinToString(" · ")

fun Obj.technologies(): List<String> =
    (get("technologies") as? JsonArray)
        ?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()

fun Obj.videoLabel(): String {
    val metadata =
        listOf("profile", "color_space", "color_primaries", "color_transfer", "pixel_format")
            .joinToString(" ") { str(it) }
            .lowercase()
    val range =
        when {
            technologies().isNotEmpty() -> null
            listOf("dolby", "dvhe", "dovi").any { it in metadata } -> "DV"
            listOf("smpte2084", "arib-std-b67", "hlg").any { it in metadata } -> "HDR"
            num("bit_depth") > 8 -> "${int("bit_depth")}-bit"
            else -> null
        }
    return parts(
        if (num("width") > 0 && num("height") > 0) "${int("width")}x${int("height")}" else null,
        str("codec").uppercase(),
        range,
    )
}

private fun languageName(code: String, locale: Locale): String {
    if (code.isBlank()) return ""
    val tag = Locale.forLanguageTag(code.replace('_', '-'))
    val name = tag.getDisplayName(locale)
    return if (name.isBlank() || name.equals(code, true)) code.uppercase()
    else name.replaceFirstChar { it.titlecase(locale) }
}

private val variant = Regex("""^\(?(VFF|VFQ|VFI|TRUEFRENCH)\)?$""", RegexOption.IGNORE_CASE)
private val whitespace = Regex("""\s+""")

fun Obj.audioLanguage() = str(if ("effective_language" in this) "effective_language" else "language")

fun Obj.audioLabel(locale: Locale, compact: Boolean = false): String {
    val language = languageName(audioLanguage(), locale)
    val codec = str("codec").uppercase()
    val layout =
        when (val n = int("channels")) {
            null,
            0 -> ""
            1,
            2 -> "$n.0"
            6 -> "5.1"
            8 -> "7.1"
            else -> "${n}ch"
        }
    val extra =
        str(if ("display_title" in this) "display_title" else "title")
            .split(whitespace)
            .filterNot { token ->
                val t = token.trimStart('(', '[').trimEnd(')', ']').uppercase()
                (codec.isNotEmpty() && t.replace("-", "") == codec.replace("-", "")) ||
                    (layout.isNotEmpty() && t == layout) ||
                    (layout == "2.0" && t in listOf("STEREO", "STÉRÉO")) ||
                    (layout == "1.0" && t == "MONO")
            }
            .joinToString(" ")
            .trim { it.isWhitespace() || it in "·|–-" }
    val dub = variant.matchEntire(extra)?.groupValues?.get(1)
    val name =
        if (language.isNotEmpty() && dub != null) "$language (${dub.uppercase()})"
        else parts(language, extra)
    if (compact) return parts(name, "$codec $layout".trim())
    val format =
        NumberFormat.getNumberInstance(locale).apply {
            maximumFractionDigits = 2
            roundingMode = RoundingMode.HALF_UP
        }
    val bitrate = num("bitrate")
    val rate =
        when {
            bitrate >= 1_000_000 -> "${format.format(bitrate/1_000_000)} Mbps"
            bitrate > 0 -> "${format.format((bitrate/1000).roundToLong())} Kbps"
            else -> null
        }
    val sample = num("sample_rate").takeIf { it > 0 }?.let { "${format.format(it/1000)} kHz" }
    return parts(name, "$codec $layout".trim(), rate, sample)
}

fun Obj.subtitleLabel(
    locale: Locale,
    unknown: String,
    forced: String,
    full: String,
    commentary: String,
): String {
    val info = obj("presentation")
    val language = languageName((info ?: this).str("language"), locale)
    val kind =
        when {
            (info?.str("forced")?.toBooleanStrictOrNull() ?: str("is_forced").toBoolean()) -> forced
            info?.str("full") == "true" -> full
            else -> null
        }
    val codec =
        when (str("codec").lowercase()) {
            "subrip" -> "SRT"
            "webvtt" -> "WebVTT"
            "mov_text" -> "TX3G"
            "hdmv_pgs_subtitle",
            "pgssub" -> "PGS"
            "dvd_subtitle",
            "dvdsub",
            "vobsub" -> "VobSub"
            "dvb_subtitle" -> "DVB"
            else -> str("codec").uppercase()
        }
    return parts(
        language.ifBlank { unknown },
        kind,
        if (info?.str("sdh") == "true") "SDH" else null,
        if (info?.str("commentary") == "true") commentary else null,
        info?.str("extra") ?: str("title"),
        codec,
    )
}
