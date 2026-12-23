package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

@Composable
fun StampCount(stamps: Int) {
    val colors = SecretTheme.colors
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier
                .size(26.dp)
                .background(if (stamps > 0) colors.point else colors.line, CircleShape),
            contentAlignment = Alignment.Center,
        ) { Icon(painterResource(R.drawable.ic_check), null, Modifier.size(16.dp), tint = if (stamps > 0) colors.onPoint else colors.onAccent) }
        Text(stringResource(R.string.stamps, stamps), style = Lettering.cardTitle)
    }
}

/** The order of a place that is no longer a secret. */
@Composable
fun NumberBadge(seq: Int) {
    val colors = SecretTheme.colors
    Surface(shape = CircleShape, color = colors.secret, contentColor = colors.onSecret) {
        Text(
            seq.toString(),
            Modifier
                .padding(vertical = 3.dp)
                .width(32.dp),
            style = Lettering.chip,
            textAlign = TextAlign.Center,
        )
    }
}
