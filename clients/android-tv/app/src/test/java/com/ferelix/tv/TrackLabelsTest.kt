package com.ferelix.tv

import java.util.Locale
import org.junit.Assert.assertEquals
import org.junit.Test

class TrackLabelsTest {
    @Test
    fun videoMatchesWebAndOmitsProfileAndFrameRate() {
        val video =
            json(
                "width" to 3840,
                "height" to 1600,
                "codec" to "hevc",
                "color_transfer" to "smpte2084",
                "profile" to "Main 10",
                "bit_depth" to 10,
                "fps" to 23.976,
            )
        assertEquals("3840x1600 · HEVC · HDR", video.videoLabel())
        assertEquals(
            "HEVC · DV",
            json("codec" to "hevc", "profile" to "Dolby Vision", "color_space" to "bt2020")
                .videoLabel(),
        )
        assertEquals("AV1 · 10-bit", json("codec" to "av1", "bit_depth" to 10).videoLabel())
        assertEquals("H264", json("codec" to "h264", "bit_depth" to 8).videoLabel())
    }

    @Test
    fun audioUsesEffectiveLanguageAndCleanDisplayTitle() {
        val french =
            json(
                "language" to "fre",
                "title" to "Français VFF AC3 5.1",
                "effective_language" to "fr",
                "display_title" to "VFF AC3 5.1",
                "codec" to "ac3",
                "channels" to 6,
                "bitrate" to 640000,
                "sample_rate" to 48000,
            )
        assertEquals(
            "Français (VFF) · AC3 5.1 · 640 Kbps · 48 kHz",
            french.audioLabel(Locale.FRANCE),
        )
        assertEquals("Français (VFF) · AC3 5.1", french.audioLabel(Locale.FRANCE, compact = true))
        val english =
            json(
                "language" to "fre",
                "effective_language" to "en",
                "display_title" to "DTS 5.1",
                "codec" to "dts",
                "channels" to 6,
                "bitrate" to 1536000,
                "sample_rate" to 44100,
            )
        assertEquals("Anglais · DTS 5.1 · 1,54 Mbps · 44,1 kHz", english.audioLabel(Locale.FRANCE))
        assertEquals("English · DTS 5.1 · 1.54 Mbps · 44.1 kHz", english.audioLabel(Locale.US))
    }

    @Test
    fun subtitlesUsePresentationAndShortFormat() {
        val sub =
            json(
                "language" to "fre",
                "title" to "FR Full PGS",
                "presentation" to json("language" to "fr", "full" to true),
                "codec" to "hdmv_pgs_subtitle",
            )
        assertEquals(
            "Français · Complets · PGS",
            sub.subtitleLabel(Locale.FRANCE, "Inconnu", "Forcés", "Complets", "Commentaires"),
        )
    }
}
