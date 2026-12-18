package com.ferelix.tv

import androidx.compose.animation.core.spring
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.gestures.BringIntoViewSpec

// Let Compose retarget the running animation when a D-pad key repeats.
@OptIn(ExperimentalFoundationApi::class)
internal object RemoteScroll : BringIntoViewSpec {
    // The pinned Foundation version still reads this spec in ContentInViewNode.
    @Suppress("OVERRIDE_DEPRECATION")
    override val scrollAnimationSpec = spring<Float>(stiffness = 480f, dampingRatio = 1f)

    override fun calculateScrollDistance(offset: Float, size: Float, containerSize: Float): Float {
        // Keep visible controls stationary. Leave room for the enlarged focused poster.
        if (size >= containerSize) return super.calculateScrollDistance(offset, size, containerSize)
        val space = containerSize - size
        val inset = minOf(containerSize * .04f, space / 2)
        return offset - offset.coerceIn(inset, space - inset)
    }
}
