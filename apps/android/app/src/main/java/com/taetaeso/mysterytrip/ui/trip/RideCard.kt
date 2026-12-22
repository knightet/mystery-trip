package com.taetaeso.mysterytrip.ui.trip

import androidx.annotation.StringRes
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.OutboundBus
import com.taetaeso.mysterytrip.data.model.ReturnBus
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.rideMode
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** The bus or train out of Daejeon, shown before the first place. */
@Composable
fun RideCard(ride: OutboundBus) =
    Ride(R.string.ride_first, ride.mode, ride.fromTerminal, ride.departAt, ride.toTerminal, ride.arriveAt, ride.fare)

/** The bus or train back to Daejeon. */
@Composable
fun RideCard(ride: ReturnBus) =
    Ride(R.string.ride_home, ride.mode, ride.fromTerminal, ride.plannedDepartAt, ride.toTerminal, null, ride.fare)

@Composable
private fun Ride(
    @StringRes title: Int,
    mode: String,
    from: String,
    leaves: ServerTime,
    to: String,
    arrives: ServerTime?,
    fare: Int?,
) {
    val colors = SecretTheme.colors
    PlainCard {
        Text(stringResource(title), style = Lettering.chip, color = colors.accent)
        Text(stringResource(R.string.ride_leaves, leaves.inSeoul(), terminal(from)), style = Lettering.cardTitle)
        val facts = listOfNotNull(
            rideMode(mode),
            stringResource(R.string.ride_to, terminal(to)),
            arrives?.let { stringResource(R.string.ride_arrives, it.inSeoul()) },
            fare?.let { stringResource(R.string.per_person, won(it)) },
        )
        Text(facts.joinToString(" · "), style = Lettering.body, color = colors.textSoft)
    }
}
