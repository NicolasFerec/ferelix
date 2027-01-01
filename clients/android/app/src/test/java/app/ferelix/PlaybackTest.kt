package app.ferelix

import android.media.MediaCodecInfo.CodecProfileLevel as PL
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class PlaybackTest {
    @Test
    fun legacyAmlogicSoftwareDecoderIsNotHardware() {
        assertFalse(hardwareDecoder("OMX.amlogic.vp8.decoder.sw", true, 28))
        assertTrue(hardwareDecoder("OMX.amlogic.hevc.decoder.awesome", true, 28))
        assertFalse(hardwareDecoder("OMX.google.h264.decoder", false, 28))
        assertTrue(hardwareDecoder("OMX.amlogic.vp8.decoder.sw", true, 29))
    }

    @Test
    fun transcodeOutputIncludesTheTestedDecoderRate() {
        for (fps in listOf(120.0, 23.976)) {
            val caps = transcodeCaps(fps, 0) { w, _, rate -> w <= 1920 && rate <= 60 }
            val limits =
                caps.single().jsonObject["Conditions"]!!.jsonArray.associate {
                    assertTrue(it.jsonObject["IsRequired"]!!.jsonPrimitive.boolean)
                    it.jsonObject.str("Property") to it.jsonObject.str("Value").toDouble()
                }
            assertEquals(1920.0, limits["Width"]!!, 0.0)
            assertEquals(minOf(60.0, fps), limits["VideoFramerate"]!!, 0.0)
        }
    }

    @Test
    fun directPlayKeepsIdleTimeoutWithoutLimitingFilmDuration() {
        val api =
            okhttp3.OkHttpClient.Builder()
                .callTimeout(45, java.util.concurrent.TimeUnit.SECONDS)
                .build()
        val startup = api.forStreamStartup()
        assertEquals(40000, startup.readTimeoutMillis)
        assertEquals(45000, startup.callTimeoutMillis)
        val media = api.forPlayback()
        assertEquals(0, media.callTimeoutMillis)
        assertEquals(api.readTimeoutMillis, media.readTimeoutMillis)
        assertEquals(45000, api.callTimeoutMillis)
    }

    @Test
    fun codecLevelsAreNotInterchangeable() {
        assertEquals(PL.HEVCMainTierLevel51, level("hevc", 153))
        assertEquals(PL.AVCLevel51, level("h264", 51))
        assertEquals(PL.AV1Level51, level("av1", 13))
        assertEquals(PL.VP9Level51, level("vp9", 51))
        assertNull(level("hevc", -99))
    }

    @Test
    fun distinguishesTenBitVariants() {
        assertEquals(PL.HEVCProfileMain10, profile(json("codec" to "hevc", "profile" to "Main 10")))
        assertEquals(PL.HEVCProfileMain, profile(json("codec" to "hevc", "bit_depth" to 8)))
        assertEquals(PL.VP9Profile2, profile(json("codec" to "vp9", "bit_depth" to 10)))
        assertEquals(PL.AVCProfileHigh10, profile(json("codec" to "h264", "profile" to "High 10")))
    }

    @Test
    fun absoluteTrackIndices() {
        val file =
            json(
                "audio_tracks" to
                    JsonArray(listOf(json("stream_index" to 2), json("stream_index" to 7))),
                "default_audio_stream_index" to 7,
            )
        assertEquals(7, file.track("audio")?.index)
        assertEquals(2, file.track("audio", 2)?.index)
        assertNull(file.track("audio", 1))
    }

    @Test
    fun normalizeServerBase() {
        assertEquals("https://media.example.org", normalizeServer(" media.example.org/ "))
        assertEquals("http://192.168.1.10:8659", normalizeServer("http://192.168.1.10:8659"))
        assertEquals("https://192.168.1.10:8659", normalizeServer("192.168.1.10:8659/"))
        assertEquals(
            "https://media.example.org/ferelix",
            normalizeServer("https://media.example.org/ferelix/"),
        )
        assertThrows(IllegalArgumentException::class.java) {
            normalizeServer("https://user:pass@media.example.org")
        }
    }

    @Test
    fun playbackInfoUsesLocalizedLabels() {
        for ((type, label) in
            listOf(
                "audio-only" to R.string.info_audio_transcode,
                "video-only" to R.string.info_video_transcode,
                "full" to R.string.info_full_transcode,
            )) {
            assertEquals(
                label,
                json("PlayMethod" to "Transcode", "TranscodingType" to type).displayMethod(),
            )
        }
        assertEquals(R.string.info_direct_stream, json("PlayMethod" to "DirectStream").displayMethod())
        assertEquals(R.string.info_direct_play, json("PlayMethod" to "DirectPlay").displayMethod())
        assertEquals(R.string.reason_direct_play_error, transcodeReasonLabel("DirectPlayError"))
        assertEquals(null, transcodeReasonLabel("FutureReason"))
        assertEquals("26.0 Mbps", formatBitrate(26000000.0))
        assertEquals("768 Kbps", formatBitrate(768000.0))
        assertEquals("1:40:50", clock(6050000))
    }
}
