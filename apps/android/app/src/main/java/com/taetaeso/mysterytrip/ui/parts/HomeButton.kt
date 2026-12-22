package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Back to the home screen, in the top left corner where other screens have their back button. The trip goes on:
 * the home screen offers to continue it.
 */
@Composable
fun HomeButton(onHome: () -> Unit, modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onHome,
        modifier = modifier
            .size(48.dp)
            .padding(4.dp),
        shape = CircleShape,
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
        shadowElevation = 2.dp,
    ) {
        Box(contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_home), stringResource(R.string.home), Modifier.size(20.dp))
        }
    }
}
