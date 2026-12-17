package com.ferelix.tv

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class CapabilitiesTest {
    @Test
    fun queryDeviceDecodersAndHdmiWithoutRequiringApi29() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val caps = Capabilities(context, Options(context))
        val report = caps.report()
        assertTrue(report, report.contains("h264 · "))
        val ac3 = json("codec" to "ac3", "channels" to 6, "sample_rate" to 48000)
        val results = android.os.Bundle()
        results.putString("decoders", report)
        results.putString("ac3", caps.pass(ac3).toString())
        InstrumentationRegistry.getInstrumentation().sendStatus(2, results)
    }
}
