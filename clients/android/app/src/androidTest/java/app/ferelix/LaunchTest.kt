package app.ferelix

import android.graphics.Bitmap
import androidx.compose.material3.Text
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.Rule
import org.junit.Test

class LaunchTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun holdsUntilReadyAndNeverReplaysOnRefresh() {
        val ready = mutableStateOf(false)
        rule.mainClock.autoAdvance = false
        rule.setContent {
            FerelixTheme {
                LaunchHost(true) {
                    LaunchReady(loaded = ready.value)
                    Text("Catalogue")
                }
            }
        }
        val cover = rule.onNodeWithTag("launch")
        fun capture(name: String) {
            val bitmap = cover.assertIsDisplayed().captureToImage().asAndroidBitmap()
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            File(context.cacheDir, "$name.png").outputStream().use {
                check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it))
            }
        }
        rule.mainClock.advanceTimeBy(240)
        capture("launch-start")
        rule.mainClock.advanceTimeBy(1100)
        capture("launch")
        rule.runOnIdle { ready.value = true }
        rule.mainClock.autoAdvance = true
        rule.waitUntil(3000) { rule.onAllNodesWithTag("launch").fetchSemanticsNodes().isEmpty() }
        rule.runOnIdle { ready.value = false }
        cover.assertDoesNotExist()
        rule.onNodeWithText("Catalogue").assertIsDisplayed()
    }
}
