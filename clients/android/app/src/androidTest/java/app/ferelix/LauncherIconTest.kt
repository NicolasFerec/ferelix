package app.ferelix

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.drawable.AdaptiveIconDrawable
import android.os.Build
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test

class LauncherIconTest {
    @Test
    fun launcherMasksTheBackgroundAndThemesOnlyTheMark() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val icon = context.packageManager.getApplicationIcon(context.packageName) as AdaptiveIconDrawable
        val bitmap = Bitmap.createBitmap(108, 108, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        icon.background.setBounds(0, 0, 108, 108)
        icon.background.draw(canvas)
        assertEquals(Color.rgb(16, 24, 39), bitmap.getPixel(0, 0))
        val mark = if (Build.VERSION.SDK_INT >= 33) icon.monochrome else icon.foreground
        assertNotNull(mark)
        bitmap.eraseColor(Color.TRANSPARENT)
        mark!!.setBounds(0, 0, 108, 108)
        mark.draw(canvas)
        assertEquals(0, Color.alpha(bitmap.getPixel(54, 74)))
        assertEquals(255, Color.alpha(bitmap.getPixel(40, 54)))
    }
}
