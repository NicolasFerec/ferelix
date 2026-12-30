package app.ferelix

import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
internal fun PrivacyButton() {
    var visible by remember { mutableStateOf(false) }
    CatalogueButton(tr(R.string.privacy)) { visible = true }
    if (visible) {
        AlertDialog(
            onDismissRequest = { visible = false },
            title = { Text(tr(R.string.privacy)) },
            text = {
                Text(
                    tr(R.string.privacy_text),
                    Modifier.heightIn(max = 380.dp).verticalScroll(rememberScrollState()),
                )
            },
            confirmButton = {
                CatalogueButton(tr(R.string.back)) { visible = false }
            },
        )
    }
}
