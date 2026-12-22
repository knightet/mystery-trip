package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.BookingSite
import com.taetaeso.mysterytrip.data.model.CourseCard
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** Where to buy the first ticket: official sites, or none for the counter. Null when it need not be booked. */
fun CourseCard.bookAhead(): List<BookingSite>? = if (bookingRecommended) outboundBus?.bookingSites.orEmpty() else null

/**
 * The first ride is a train or an intercity bus, which can sell out. The sites open in the browser; nothing is
 * booked from here.
 *
 * @param sites the official ones the server knows. None: the ticket is bought at the counter
 */
@Composable
fun BookAhead(sites: List<BookingSite>) {
    val colors = SecretTheme.colors
    val browser = LocalUriHandler.current
    PlainCard {
        Text(stringResource(R.string.book_ahead_title), style = Lettering.cardTitle)
        Text(
            stringResource(if (sites.isEmpty()) R.string.book_ahead_counter else R.string.book_ahead_sites),
            style = Lettering.body,
            color = colors.textSoft,
        )
        if (sites.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                sites.forEach { site ->
                    // A phone without a browser has nowhere to open it. Then the name is still there to look up.
                    SideButton(site.siteName, { runCatching { browser.openUri(site.url) } })
                }
            }
        }
        Text(stringResource(R.string.book_ahead_home), style = Lettering.note, color = colors.textSoft)
    }
}
