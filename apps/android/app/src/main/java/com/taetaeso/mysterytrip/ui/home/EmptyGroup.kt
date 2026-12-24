package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** A group without a trip: fainter than a card with one, and nothing to press. */
@Composable
internal fun EmptyGroup(text: String) {
    val colors = SecretTheme.colors
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.background,
        contentColor = colors.textSoft,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Text(text, Modifier.padding(horizontal = 16.dp, vertical = 12.dp), style = Lettering.note)
    }
}
