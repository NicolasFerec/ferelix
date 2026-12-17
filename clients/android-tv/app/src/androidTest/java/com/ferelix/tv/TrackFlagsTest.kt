package com.ferelix.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TrackFlagsTest {
    @Test
    fun resolveAudioRegionsLikeWeb() {
        fun flag(raw: String, effective: String?, title: String = "") =
            json("language" to raw, "effective_language" to effective, "title" to title).flagRegion()

        assertEquals("FR", flag("fr-CA", "fr", "VFF"))
        assertEquals("CA", flag("fre", "fr", "Français VFQ EAC3"))
        assertEquals("CA", flag("fr_CA", "fr"))
        assertNull(flag("fre", "fr", "VFF / VFQ"))
        assertNull(flag("fre", "fr", "VFI"))
        assertEquals("GB", flag("fre", "en"))
        assertEquals("US", flag("en-US", "en"))
        assertEquals("PT", flag("pt-PT", "pt"))
        assertEquals("JP", flag("jpn", null))
        assertEquals("FR", flag("fre", null))
        assertEquals("GB", flag("eng", null))
        assertNull(flag("und", null))
        assertNull(flag("not a tag", null))
    }

    @Test
    fun useSubtitlePresentationWhenPresent() {
        fun subtitle(language: String?) =
            json("language" to "fr", "presentation" to json("language" to language)).flagRegion()

        assertEquals("JP", subtitle("ja"))
        assertNull(subtitle(null))
    }
}
