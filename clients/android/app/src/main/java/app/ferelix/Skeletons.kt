package app.ferelix

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*

@Composable internal fun Block(modifier: Modifier) = Spacer(modifier.background(Panel, Corners))

// Reserve the line box, including font scaling, rather than only the painted bar.
@Composable
internal fun SkeletonLine(width: Float, line: TextUnit, modifier: Modifier = Modifier) {
    Box(
        modifier.fillMaxWidth(width).height(with(LocalDensity.current) { line.toDp() }),
        contentAlignment = Alignment.CenterStart,
    ) {
        Block(Modifier.fillMaxWidth().fillMaxHeight(.62f))
    }
}

// Material trims the first and last line. Measure headings with the same font.
@Composable
private fun HeadingSkeleton(size: TextUnit, modifier: Modifier) {
    Box(modifier.clearAndSetSemantics {}) {
        Text(" ", fontSize = size, fontWeight = FontWeight.Bold)
        Box(Modifier.matchParentSize(), contentAlignment = Alignment.CenterStart) {
            Block(Modifier.fillMaxWidth().fillMaxHeight(.65f))
        }
    }
}

@Composable
internal fun PosterSkeleton(
    modifier: Modifier = Modifier,
    context: PosterContext = PosterContext.Catalogue,
) {
    val episode = context == PosterContext.Season
    Column(modifier.tvPosterWidth(episode).padding(3.dp)) {
        Block(Modifier.fillMaxWidth().aspectRatio(if (episode) StillAspect else PosterAspect))
        SkeletonLine(.77f, 20.sp, Modifier.padding(top = 12.dp))
        SkeletonLine(.58f, 16.sp)
        if (episode)
            SkeletonLine(.42f, 16.sp, Modifier.padding(top = 4.dp))
    }
}

internal val homePadding = PaddingValues(top = 22.dp, bottom = 32.dp)
internal val recommendedPadding = PaddingValues(vertical = 14.dp)
internal val shelfRowSpacing = Arrangement.spacedBy(10.dp)

@Composable
internal fun ShelfSkeleton() {
    val layout = shelfLayout()
    HeadingSkeleton(18.sp, Modifier.padding(start = layout.headingStart).width(174.dp))
    LazyRow(
        Modifier.fillMaxWidth(),
        userScrollEnabled = false,
        horizontalArrangement = Arrangement.spacedBy(layout.gap),
        contentPadding = layout.padding,
    ) {
        items(10) { PosterSkeleton(Modifier.width(layout.posterWidth)) }
    }
}

@Composable
internal fun CatalogueSkeleton(padding: PaddingValues = homePadding) {
    val touch = mobile()
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val height = if (touch) 0.dp else previewHeight(maxHeight)
        LazyColumn(
            Modifier.fillMaxSize(),
            userScrollEnabled = false,
            contentPadding = if (touch) padding else previewPadding,
            verticalArrangement = shelfRowSpacing,
        ) {
            items(3) { index ->
                Column {
                    if (!touch && index == 0) {
                        PreviewSkeleton(height)
                        Spacer(Modifier.height(previewGap))
                    }
                    ShelfSkeleton()
                }
            }
        }
    }
}

internal fun LazyGridScope.loadingSection(columns: Int) {
    item(span = { GridItemSpan(maxLineSpan) }) {
        HeadingSkeleton(19.sp, Modifier.padding(top = 10.dp).fillMaxWidth(.24f))
    }
    items(columns * 3) { PosterSkeleton(context = PosterContext.Collection) }
}

@Composable
internal fun PersonSkeleton() {
    val columns = gridColumns()
    LazyVerticalGrid(
        GridCells.Fixed(columns),
        Modifier.fillMaxSize(),
        userScrollEnabled = false,
        contentPadding = personPadding,
        horizontalArrangement = readerColumns,
        verticalArrangement = personRows,
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            PersonHeader({ Block(it) }) {
                SkeletonLine(.5f, 32.sp)
                SkeletonLine(.24f, 24.sp)
                SkeletonLine(.37f, 24.sp)
                Column {
                    repeat(4) { SkeletonLine(if (it == 3) .58f else .94f, 20.sp) }
                }
            }
        }
        loadingSection(columns)
    }
}

@Composable
internal fun DetailSkeleton(kind: String?, back: () -> Unit) {
    val episode = kind == "episode"
    Column(
        Modifier.fillMaxSize().clipToBounds().wrapContentHeight(Alignment.Top, unbounded = true)
    ) {
        DetailIntro(null, false, Modifier, back, { Block(it) }, heading = {
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                SkeletonLine(.62f, 32.sp)
                if (episode || kind == "movie") SkeletonLine(.32f, 32.sp)
                if (episode) SkeletonLine(.46f, 24.sp)
            }
            if (kind != "collection")
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    SkeletonLine(.55f, 24.sp)
                    SkeletonLine(.24f, 24.sp)
                }
        }) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Block(Modifier.size(106.dp, 39.dp))
                repeat(2) { Block(Modifier.size(39.dp)) }
            }
            Column {
                repeat(3) { SkeletonLine(if (it == 2) .64f else .94f, 28.sp) }
            }
        }
    }
}
