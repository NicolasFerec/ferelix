package app.ferelix

import android.media.MediaMetadataRetriever
import android.net.Uri
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class DemoTest {
    @get:Rule val rule = createComposeRule()
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun bundledFilmsArePlayable() {
        for (film in demoFilms) {
            val reader = MediaMetadataRetriever()
            try {
                reader.setDataSource(context, Uri.parse("android.resource://${context.packageName}/${film.clip}"))
                assertTrue(reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong() > 0)
                checkNotNull(reader.frameAtTime).recycle()
            } finally {
                reader.release()
            }
        }
    }

    @Test
    fun playAndReturnWithoutAnAccount() {
        var exited = false
        rule.setContent { DemoLibrary { exited = true } }
        for (film in demoFilms) rule.onNodeWithText(film.title).assertExists()
        rule.onAllNodesWithText(context.getString(R.string.play)).onFirst().performClick()
        rule.onNodeWithText(context.getString(R.string.demo_note)).assertDoesNotExist()
        val back = rule.onNodeWithText(context.getString(R.string.back))
        back.performClick()
        rule.onNodeWithText(context.getString(R.string.demo_note)).assertExists()
        back.performClick()
        rule.runOnIdle { assertTrue(exited) }
    }
}
