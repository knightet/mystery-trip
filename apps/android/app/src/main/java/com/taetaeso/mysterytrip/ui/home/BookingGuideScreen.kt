package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.IconTile
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** Where to buy the tickets for a trip. The sites open in the browser; nothing is booked from here. */
@Composable
fun BookingGuideScreen(onBack: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.booking_headline),
        title = stringResource(R.string.booking_title),
        onBack = onBack,
        note = stringResource(R.string.booking_note),
        buttons = {},
    ) {
        TicketKinds.forEach { Kind(it) }
    }
}

@Composable
private fun Kind(kind: TicketKind) {
    val colors = SecretTheme.colors
    val browser = LocalUriHandler.current
    PlainCard {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(kind.icon)
            Text(stringResource(kind.title), Modifier.semantics { heading() }, style = Lettering.keyword)
        }
        Text(stringResource(kind.body).emphasized(), style = Lettering.body, color = colors.textSoft)
        if (kind.sites.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                kind.sites.forEach { site ->
                    // A phone without a browser has nowhere to open it. Then the name is still there to look up.
                    SideButton(stringResource(site.name), { runCatching { browser.openUri(site.address) } }, icon = R.drawable.ic_out)
                }
            }
        }
    }
}
