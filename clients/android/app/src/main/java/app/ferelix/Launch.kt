package app.ferelix

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.clearAndSetSemantics
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull

internal fun launchReady(login: Boolean, loaded: Boolean, failed: Boolean) = login || loaded || failed

internal fun coldLaunch(firstActivity: Boolean, restored: Boolean) = firstActivity && !restored

private fun revealFraction(t: Float) = FastOutSlowInEasing.transform(((t - .22f) / .64f).coerceIn(0f, 1f))

private val LocalLaunch = staticCompositionLocalOf<CompletableDeferred<Unit>?> { null }

@Composable
internal fun LaunchReady(login: Boolean = false, loaded: Boolean = false, failed: Boolean = false) {
    val ready = LocalLaunch.current ?: return
    if (launchReady(login, loaded, failed)) SideEffect { ready.complete(Unit) }
}

@Composable
internal fun LaunchHost(cold: Boolean, content: @Composable () -> Unit) {
    var visible by remember { mutableStateOf(cold) }
    val ready = remember { CompletableDeferred<Unit>() }
    Box(Modifier.fillMaxSize().onPreviewKeyEvent { visible }) {
        Box(if (visible) Modifier.clearAndSetSemantics {} else Modifier) {
            CompositionLocalProvider(LocalLaunch provides if (visible) ready else null, content = content)
        }
        if (visible) {
            val progress = remember { Animatable(0f) }
            val opacity = remember { Animatable(1f) }
            LaunchedEffect(Unit) {
                progress.animateTo(1f, tween(1050, easing = androidx.compose.animation.core.LinearEasing))
                // A slow or unreachable server must not trap the user behind the logo.
                withTimeoutOrNull(7000) { ready.await() }
                opacity.animateTo(0f, tween(220))
                visible = false
            }
            BoxWithConstraints(
                Modifier.fillMaxSize().testTag("launch").graphicsLayer { alpha = opacity.value }
                    .background(Color.Black)
                    .pointerInput(Unit) { awaitPointerEventScope {
                        while (true) awaitPointerEvent().changes.forEach { it.consume() }
                    } },
                contentAlignment = Alignment.Center,
            ) {
                val width = minOf(maxWidth * .66f, maxHeight * .55f)
                Logo(
                    Modifier.width(width).aspectRatio(295f / 94f).graphicsLayer {
                        val t = progress.value
                        val reveal = revealFraction(t)
                        alpha = (t / .22f).coerceAtMost(1f)
                        translationX = size.width * .42f * (1f - reveal)
                        scaleX = 1f + .18f * (1f - reveal)
                        scaleY = scaleX
                    }.drawWithContent {
                        val reveal = revealFraction(progress.value)
                        // The top of the F extends beyond the left edge of the e.
                        val top = size.width * (.245f + .755f * reveal)
                        val bottom = size.width * (.23f + .77f * reveal)
                        val mask = Path().apply {
                            lineTo(top, 0f)
                            lineTo(top, size.height * .34f)
                            lineTo(bottom, size.height * .34f)
                            lineTo(bottom, size.height)
                            lineTo(0f, size.height)
                            close()
                        }
                        clipPath(mask) { this@drawWithContent.drawContent() }
                    }
                )
            }
        }
    }
}
