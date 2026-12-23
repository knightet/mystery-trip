package com.taetaeso.mysterytrip.ui.trip

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.HorizontalDivider
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.Ride
import com.taetaeso.mysterytrip.data.model.Seoul
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.CardLabel
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.parts.rideIcon
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** A ticket to see to before the day, and whether it is for the way there or back. */
data class Ticket(val ride: Ride, @param:StringRes val way: Int)

/** Every train and intercity bus of the trip, there and back. A ride without booking sites at all needs no ticket ahead. */
val TripPublic.tickets: List<Ticket>
    get() = (ridesOut.map { Ticket(it, R.string.tickets_out) } + ridesHome.map { Ticket(it, R.string.tickets_home) })
        .filter { it.ride.bookingSites != null }

/** The tickets there and back in one place, as long as they can still be used. */
@Composable
fun TicketsCard(trip: TripPublic) {
    val left = trip.tickets.filterNot { it.ride.departAt.isPast() }
    if (left.isEmpty()) return
    PlainCard {
        CardLabel(stringResource(R.string.tickets_title), R.drawable.ic_ticket)
        left.forEachIndexed { index, (ride, way) ->
            if (index > 0) HorizontalDivider(color = SecretTheme.colors.line)
            PicturedText(stringResource(way), rideIcon(ride.mode))
            RideText(ride)
            BookAhead(ride)
        }
    }
}

/** Where to buy the ticket for [ride]. The sites open in the browser; nothing is booked from here. */
@Composable
fun BookAhead(ride: Ride) {
    val sites = ride.bookingSites ?: return
    val browser = LocalUriHandler.current
    if (sites.isEmpty()) Note(stringResource(R.string.book_ahead_counter))
    sites.forEach { site ->
        // A phone without a browser has nowhere to open it. Then the name is still there to look up.
        SideButton(site.siteName, { runCatching { browser.openUri(site.url) } }, Modifier.fillMaxWidth(), icon = R.drawable.ic_out)
        if (site.prefilled) {
            Note(stringResource(R.string.book_ahead_filled))
        } else if (site.fromStation != null && site.toStation != null) {
            val day = dayText(ride.departAt.atZoneSameInstant(Seoul).toLocalDate())
            Note(stringResource(R.string.book_ahead_pick, site.fromStation, site.toStation, day, ride.departAt.inSeoul()))
        }
    }
}
