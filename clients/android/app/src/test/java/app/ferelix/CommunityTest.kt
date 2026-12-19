package app.ferelix

import org.junit.Assert.*
import org.junit.Test

class CommunityTest {
    @Test
    fun onlySingleVideoTracksAreImplicit() {
        val single = json("0" to "H264")
        assertEquals(0, singleVideoTrack("video", single))
        assertEquals(7, singleVideoTrack("video", json("7" to "HEVC")))
        assertNull(singleVideoTrack("video", json("0" to "H264", "1" to "HEVC")))
        assertNull(singleVideoTrack("video", null))
        assertNull(singleVideoTrack("audio", single))
        assertNull(singleVideoTrack("subtitles", single))
    }

    @Test
    fun maintenanceRemindersAreScopedToRevisionAndWindow() {
        val n =
            json(
                "id" to 4,
                "revision" to 3,
                "reminder" to true,
                "starts" to 1,
                "maintenance" to 3600000,
            )
        assertNull(reminderKey(n, 1000))
        assertEquals("notice:4:3:30", reminderKey(n, 1800000))
        assertEquals("notice:4:3:10", reminderKey(n, 3000000))
        assertEquals("notice:4:3:2", reminderKey(n, 3480000))
        assertNull(reminderKey(n, 3600000))
        assertNull(reminderKey(json("reminder" to false), 0))
    }
}
