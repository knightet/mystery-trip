package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.Ride
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.StageText
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.rideMode
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.parts.won
import java.time.Duration

/** One bus or train between two regions: when, where, and how long. */
@Composable
fun RideText(ride: Ride) = StageText(
    stringResource(R.string.ride_board, ride.departAt.inSeoul(), rideMode(ride.mode)),
    listOfNotNull(
        stringResource(R.string.ride_from_to, terminal(ride.fromTerminal), terminal(ride.toTerminal)),
        listOfNotNull(
            ride.arriveAt?.let { stringResource(R.string.ride_arrives, it.inSeoul()) },
            ride.arriveAt?.let { duration(Duration.between(ride.departAt, it).toMinutes().toInt()) },
            ride.fare?.let { stringResource(R.string.per_person, won(it)) },
        ).joinToString(" · ").ifEmpty { null },
    ).joinToString("\n"),
)

/** Said before a ride that leaves from another terminal than the one before it arrived at. Null when it is the same. */
@Composable
fun changeText(before: Ride?, ride: Ride): String? =
    if (before == null || before.toTerminal == ride.fromTerminal) null
    else stringResource(R.string.ride_change, terminal(before.toTerminal), terminal(ride.fromTerminal))
