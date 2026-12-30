@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView

internal data class DemoFilm(val title: String, val cover: Int, val clip: Int)

internal val demoFilms = listOf(
    DemoFilm("Alta", R.drawable.demo_alta_cover, R.raw.demo_alta),
    DemoFilm("Écume", R.drawable.demo_ecume_cover, R.raw.demo_ecume),
    DemoFilm("Nocturne", R.drawable.demo_nocturne_cover, R.raw.demo_nocturne),
)

// Never create an Api, persist a login, or touch a user's library in the offline preview.
@Composable
internal fun DemoLibrary(exit: () -> Unit) {
    var selected by rememberSaveable { mutableIntStateOf(0) }
    var watching by rememberSaveable { mutableStateOf(false) }
    var positions by rememberSaveable { mutableStateOf(LongArray(demoFilms.size)) }
    val scroll = rememberScrollState()
    BackHandler { if (watching) watching = false else exit() }
    if (watching) {
        DemoPlayer(demoFilms[selected], positions[selected], { position ->
            positions = positions.copyOf().apply { this[selected] = position }
        }) {
            watching = false
        }
        return
    }
    Column(
        Modifier.fillMaxSize().background(Night).safeDrawingPadding()
            .verticalScroll(scroll).padding(if (mobile()) 20.dp else 40.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Logo()
            Spacer(Modifier.weight(1f))
            CatalogueButton(tr(R.string.back), onClick = exit)
        }
        Text(tr(R.string.demo_note), color = Muted)
        demoFilms.forEachIndexed { index, film ->
            Row(
                Modifier.fillMaxWidth().background(Panel, Corners).padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Image(painterResource(film.cover), null, Modifier.fillMaxWidth(.38f).aspectRatio(16f / 9))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(film.title)
                    CatalogueButton(
                        tr(if (positions[index] > 0) R.string.continue_play else R.string.play),
                        if (selected == index) Modifier.initialFocus() else Modifier,
                        primary = true,
                    ) {
                        selected = index
                        watching = true
                    }
                }
            }
        }
        PrivacyButton()
    }
}

@Composable
private fun DemoPlayer(film: DemoFilm, start: Long, save: (Long) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    val player = remember(film) {
        ExoPlayer.Builder(context).build().apply {
            setMediaItem(MediaItem.fromUri("android.resource://${context.packageName}/${film.clip}"), start)
            prepare()
            playWhenReady = true
        }
    }
    DisposableEffect(player) {
        onDispose {
            save(if (player.playbackState == Player.STATE_ENDED) 0L else player.currentPosition)
            player.release()
        }
    }
    LifecycleResumeEffect(player) {
        onPauseOrDispose { player.pause() }
    }
    Box(Modifier.fillMaxSize().background(Night).safeDrawingPadding()) {
        AndroidView(
            factory = {
                PlayerView(it).apply {
                    this.player = player
                    requestFocus()
                }
            },
            modifier = Modifier.fillMaxSize(),
        )
        CatalogueButton(tr(R.string.back), Modifier.align(Alignment.TopStart).padding(16.dp), onClick = close)
    }
}
