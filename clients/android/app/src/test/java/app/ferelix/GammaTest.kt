package app.ferelix

import org.junit.Assert.*
import org.junit.Test

class GammaTest {
    @Test
    fun rightBrightensAndLeftDarkens() {
        assertEquals(1.3f, gammaExponent(-31), 0f)
        assertEquals(1f, gammaExponent(0), 0f)
        assertEquals(.7f, gammaExponent(31), 0f)
        for (i in -30 until 30) assertTrue(gammaExponent(i) > gammaExponent(i + 1))
    }

    @Test
    fun usesSdrAfterVideoTranscodeButKeepsHdrForAudioOnly() {
        val video = json("color_transfer" to "smpte2084")
        val audio = json("PlayMethod" to "Transcode", "TranscodingType" to "audio-only")
        val full = json("PlayMethod" to "Transcode", "TranscodingType" to "full")
        assertEquals(GammaProfile.SDR, gammaProfile(video, full, true))
        assertEquals(GammaProfile.SDR, gammaProfile(null, audio, true))
        assertEquals(GammaProfile.HDR_ON_HDR, gammaProfile(video, audio, true))
        assertEquals(GammaProfile.HDR_ON_SDR, gammaProfile(video, audio, false))
    }
}
