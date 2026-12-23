package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.painterResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** Asks before something that cannot be taken back. [text] may have words in bold, see [emphasized]. */
@Composable
fun AskDialog(title: String, text: String, yes: String, no: String, onNo: () -> Unit, onYes: () -> Unit) = AlertDialog(
    onDismissRequest = onNo,
    icon = { Icon(painterResource(R.drawable.ic_warning), null, tint = SecretTheme.colors.warning) },
    title = { Text(title, style = Lettering.button) },
    text = { Text(text.emphasized(), style = Lettering.body) },
    confirmButton = { TextButton(onYes) { Text(yes, style = Lettering.cardTitle) } },
    dismissButton = { TextButton(onNo) { Text(no, style = Lettering.cardTitle) } },
)
