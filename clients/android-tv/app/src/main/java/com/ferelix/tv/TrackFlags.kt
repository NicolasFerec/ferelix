package com.ferelix.tv

import android.icu.util.ULocale
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.imageResource
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import java.util.IllformedLocaleException
import java.util.Locale

private val france = Regex("""\b(VFF|TrueFrench)\b""", RegexOption.IGNORE_CASE)
private val canada = Regex("""\b(VFQ|Québec|Quebec)\b""", RegexOption.IGNORE_CASE)
private val international = Regex("""\bVFI\b""", RegexOption.IGNORE_CASE)

private fun parseTag(code: String): ULocale? {
    if (code.isBlank()) return null
    val locale =
        try {
            Locale.Builder().setLanguageTag(code.replace('_', '-')).build()
        } catch (_: IllformedLocaleException) {
            return null
        }
    if (locale.language in listOf("", "und", "mul", "zxx", "mis")) return null
    return ULocale.createCanonical(ULocale.forLocale(locale).name)
}

// Keep language precedence and regional overrides aligned with services/trackFlags.ts.
fun Obj.flagRegion(): String? {
    val raw = str("language")
    val code =
        obj("presentation")?.str("language")
            ?: if ("effective_language" in this) str("effective_language") else raw
    val tag = parseTag(code) ?: return null
    val title = str("title")
    if (tag.language == "fr") {
        val vff = france.containsMatchIn(title)
        val vfq = canada.containsMatchIn(title)
        if (vff && vfq) return null
        if (vff) return "FR"
        if (vfq) return "CA"
    }
    if (tag.country.isNotEmpty()) return tag.country
    val original = parseTag(raw)
    if (original?.language == tag.language && original.country.isNotEmpty()) return original.country
    if (tag.language == "fr" && international.containsMatchIn(title)) return null
    if (tag.language == "en") return "GB"
    return ULocale.addLikelySubtags(tag).country.ifEmpty { null }
}

@Composable
fun rememberFlagSheet(): FlagSheet {
    val resources = LocalResources.current
    return remember(resources) {
        FlagSheet(
            ImageBitmap.imageResource(resources, R.drawable.track_flags),
            resources.getString(R.string.flag_regions).split(' '),
        )
    }
}

class FlagSheet(private val sheet: ImageBitmap, private val regions: List<String>) {
    @Composable
    fun Flag(region: String, endPadding: androidx.compose.ui.unit.Dp = 8.dp) {
        val index = regions.binarySearch(region)
        if (index < 0) return
        val shape = RoundedCornerShape(2.dp)
        Canvas(
            Modifier.padding(end = endPadding)
                .size(16.dp, 12.dp)
                .clip(shape)
                .border(0.5.dp, Color.White.copy(.15f), shape)
        ) {
            drawImage(
                sheet,
                srcOffset = IntOffset(index % 16 * 64, index / 16 * 48),
                srcSize = IntSize(64, 48),
                dstSize = IntSize(size.width.toInt(), size.height.toInt()),
            )
        }
    }
}
