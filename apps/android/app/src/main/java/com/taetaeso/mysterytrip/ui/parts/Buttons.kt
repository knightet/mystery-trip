package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * The one thing to do next on a screen.
 *
 * @param note a few words more, below [text]
 */
@Composable
fun MainButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    note: String? = null,
) {
    val colors = SecretTheme.colors
    WideButton(text, onClick, modifier, enabled, container = colors.accent, content = colors.onAccent, border = null, note)
}

/** Anything else that can be done, next to or instead of the main button. */
@Composable
fun SideButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    val colors = SecretTheme.colors
    WideButton(
        text, onClick, modifier, enabled,
        container = colors.card,
        content = colors.text,
        border = BorderStroke(1.dp, colors.line),
    )
}

@Composable
private fun WideButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier,
    enabled: Boolean,
    container: Color,
    content: Color,
    border: BorderStroke?,
    note: String? = null,
) {
    val colors = SecretTheme.colors
    Button(
        onClick = onClick,
        modifier = modifier.heightIn(min = 54.dp),
        enabled = enabled,
        shape = RoundedCornerShape(16.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = container,
            contentColor = content,
            disabledContainerColor = colors.quiet,
            disabledContentColor = colors.textOff,
        ),
        border = border,
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(text, style = Lettering.button, textAlign = TextAlign.Center)
            if (note != null) Text(note, style = Lettering.note, textAlign = TextAlign.Center)
        }
    }
}
