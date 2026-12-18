package com.ferelix.tv

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.unit.dp

@Composable private fun Block(modifier: Modifier) = Spacer(modifier.background(Panel, Corners))

@Composable
internal fun PosterSkeleton(modifier: Modifier = Modifier) {
    Column(modifier.padding(3.dp)) {
        Block(Modifier.fillMaxWidth().aspectRatio(2f / 3))
        Spacer(Modifier.height(14.dp))
        Block(Modifier.fillMaxWidth(.77f).height(14.dp))
        Spacer(Modifier.height(8.dp))
        Block(Modifier.fillMaxWidth(.42f).height(10.dp))
    }
}

@Composable
internal fun CatalogueSkeleton(grid: Boolean = false) {
    Column(
        Modifier.fillMaxSize()
            .clipToBounds()
            .wrapContentHeight(Alignment.Top, unbounded = true)
            .padding(vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(24.dp),
    ) {
        repeat(2) {
            if (!grid) {
                Block(Modifier.padding(start = 34.dp).size(174.dp, 18.dp))
            }
            Row(
                Modifier.fillMaxWidth()
                    .then(
                        if (grid) Modifier
                        else
                            Modifier.wrapContentWidth(Alignment.Start, unbounded = true)
                                .padding(horizontal = 32.dp)
                    ),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                repeat(6) {
                    PosterSkeleton(if (grid) Modifier.weight(1f) else Modifier.width(175.dp))
                }
            }
        }
    }
}

@Composable
internal fun DetailSkeleton() {
    Row(
        Modifier.fillMaxSize().padding(34.dp),
        horizontalArrangement = Arrangement.spacedBy(28.dp),
    ) {
        Block(Modifier.size(200.dp, 300.dp))
        Column(verticalArrangement = Arrangement.spacedBy(20.dp)) {
            Block(Modifier.fillMaxWidth(.65f).height(34.dp))
            Block(Modifier.fillMaxWidth(.42f).height(16.dp))
            Block(Modifier.size(132.dp, 40.dp))
            repeat(3) { Block(Modifier.fillMaxWidth(if (it == 2) .6f else .93f).height(14.dp)) }
        }
    }
}
