package app.ferelix

import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.key.*
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
internal fun PrivacyButton() {
    var visible by remember { mutableStateOf(false) }
    CatalogueButton(tr(R.string.privacy)) { visible = true }
    if (visible) {
        val scroll = rememberScrollState()
        val scope = rememberCoroutineScope()
        AlertDialog(
            modifier = Modifier.onPreviewKeyEvent { event ->
                if (event.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                val direction = when (event.key) {
                    Key.DirectionDown -> 1
                    Key.DirectionUp -> -1
                    else -> return@onPreviewKeyEvent false
                }
                scope.launch { scroll.scrollTo(scroll.value + direction * scroll.viewportSize / 3) }
                true
            },
            onDismissRequest = { visible = false },
            title = { Text(tr(R.string.privacy)) },
            text = {
                Text(
                    tr(R.string.privacy_text),
                    Modifier.heightIn(max = 380.dp).verticalScroll(scroll),
                )
            },
            confirmButton = {
                CatalogueButton(tr(R.string.back), Modifier.initialFocus()) { visible = false }
            },
        )
    }
}
