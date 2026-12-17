package com.ferelix.tv

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.serialization.json.JsonArray
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class RemoteTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun selectSecondaryTrackUsingOnlyRemote() {
        val file =
            json(
                "audio_tracks" to
                    JsonArray(
                        listOf(
                            json("codec" to "aac", "stream_index" to 3, "language" to "fr"),
                            json("codec" to "ac3", "stream_index" to 9, "language" to "en"),
                        )
                    )
            )
        rule.setContent {
            var audio by remember { mutableIntStateOf(3) }
            Column {
                Row {
                    Action("A", Modifier.initialFocus()) {}
                    Action("B") {}
                }
                TrackButtons(file, audio, -1, { audio = it }, {})
            }
        }
        rule.onNodeWithText("A").assertIsFocused().performKeyInput { pressKey(Key.DirectionRight) }
        rule.onNodeWithText("B").assertIsFocused().performKeyInput { pressKey(Key.DirectionDown) }
        rule.onNodeWithText("AAC", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule
            .onAllNodesWithText("AAC", substring = true)
            .filterToOne(hasAnyAncestor(isPopup()))
            .assertIsFocused()
            .performKeyInput {
                pressKey(Key.DirectionDown)
            }
        rule.onNodeWithText("AC3", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule.onNodeWithText("AC3", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule
            .onAllNodesWithText("AC3", substring = true)
            .filterToOne(hasAnyAncestor(isPopup()))
            .assertIsFocused()
    }
}
