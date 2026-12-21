package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * When the traveller has to leave the last place to catch the ride home.
 * @param urgent true from return_alert_at on
 */
@Composable
fun LastRideBanner(leaveBy: ServerTime, urgent: Boolean, modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    val signal = if (urgent) colors.warning else colors.accent
    Surface(
        modifier
            .fillMaxWidth()
            .semantics(mergeDescendants = true) {},
        shape = RoundedCornerShape(16.dp),
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, if (urgent) colors.warning else colors.line),
    ) {
        Row(
            Modifier.padding(12.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier
                    .size(38.dp)
                    .background(colors.accentSoft, RoundedCornerShape(12.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(painterResource(R.drawable.ic_clock), null, Modifier.size(20.dp), tint = signal)
            }
            Column {
                Text(
                    stringResource(if (urgent) R.string.last_ride_now else R.string.last_ride_later),
                    style = Lettering.cardTitle,
                    color = if (urgent) colors.warning else colors.text,
                )
                Text(
                    stringResource(R.string.last_ride_leave_by, leaveBy.inSeoul()),
                    style = Lettering.note,
                    color = colors.textSoft,
                )
            }
        }
    }
}
