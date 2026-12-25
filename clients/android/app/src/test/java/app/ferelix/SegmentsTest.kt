package app.ferelix

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class SegmentsTest {
    @Test
    fun automaticNeedsBothConsentAndValidation() {
        val response = Json.parseToJsonElement(
            """{"SkipPreferences":{"intro":"off","credits":"auto"},"MediaSegments":[
            {"kind":"intro","start_ms":0,"end_ms":31000,"automatic":true},
            {"kind":"credits","start_ms":135000,"end_ms":150000,"automatic":false},
            {"kind":"credits","start_ms":160000,"end_ms":180000,"automatic":true}]}"""
        ).jsonObject
        val ranges = skipRanges(response)
        assertEquals(2, ranges.size)
        assertFalse(ranges.first().automatic)
        assertTrue(ranges.last().automatic)
        assertTrue(skipRanges(Obj(emptyMap())).isEmpty())
        assertFalse(skipRanges(Obj(response - "SkipPreferences")).any { it.automatic })
    }
}
