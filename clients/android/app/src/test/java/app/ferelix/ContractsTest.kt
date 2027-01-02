package app.ferelix

import java.io.File
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class ContractsTest {
    @Test
    fun launch() {
        for (case in cases("launch")) {
            fun flag(key: String) = case.getValue(key).jsonPrimitive.boolean
            assertEquals(case.str("name"), flag("ready"), launchReady(flag("login"), flag("loaded"), flag("failed")))
        }
    }

    private fun load(path: String) =
        Json.parseToJsonElement(File("../../../contracts/$path.json").readText())

    private fun cases(name: String) =
        load("scenarios/$name").jsonArray.map { it.jsonObject }.also { assertTrue(it.isNotEmpty()) }

    @Test
    fun viewing() {
        for (case in cases("viewing")) {
            val active = (case["projectedActive"] ?: case["active"])!!.jsonPrimitive.boolean
            val position = case.num("position")
            val view = json(
                "position_seconds" to position,
                "duration_seconds" to case["duration"],
                "remaining_seconds" to case.int("end")?.minus(position),
                "resume_active" to active,
                "watched" to case["watched"],
                "progress_percent" to case["percent"],
            )
            val expected = case.num("percent") / 100
            assertEquals(case.str("name"), expected, view.posterFraction().toDouble(), .00001)
            if (active) assertEquals(case.int("minutes"), remainingMinutes(view))
            if ("links" !in case) {
                val file = json("id" to 1, "user_view" to view, "progress_percent" to case["percent"])
                assertEquals(expected, file.posterFraction().toDouble(), .00001)
                assertEquals(if (active) (position * 1000).toLong() else 0L,
                    file.playbackTarget(null, true)!!.positionMs)
                assertEquals(expected, Obj(file - "progress_percent").posterFraction().toDouble(), .00001)
            }
        }
    }

    @Test
    fun continueOrder() {
        for (case in cases("continue")) {
            val list = continueWatching(case.list("active"), case.list("next"))
            assertEquals(case["ids"]!!.jsonArray.map { it.jsonPrimitive.int }, list.map { it.int("id") })
        }
    }

    @Test
    fun resolvedTracks() {
        for (case in cases("tracks")) {
            val file = Obj(load("fixtures/tracks").jsonObject + json(
                "default_audio_stream_index" to case["audio"],
                "default_subtitle_stream_index" to case.int("subtitle")?.takeIf { it >= 0 },
            ))
            assertEquals(case.int("audio"), file.resolveAudio(-2))
            assertEquals(case.int("subtitle"), file.resolveSubtitle(-2))
            assertEquals(-1, file.resolveSubtitle(-1))
            assertEquals(1, file.resolveAudio(1))
        }
    }

    @Test
    fun playbackDefaults() {
        for (case in cases("preferences")) {
            val initial = case.obj("initial")!!.playbackPreferences()
            val expected = case.obj("expected")!!.playbackPreferences()
            assertEquals(case.str("name"), case.obj("changes"), expected.changes(initial))
            assertTrue(expected.audio in playbackLanguages(java.util.Locale.US, false, initial.audio))
            assertTrue(expected.subtitles in playbackLanguages(java.util.Locale.FRENCH, true, initial.subtitles))
        }
    }
}
