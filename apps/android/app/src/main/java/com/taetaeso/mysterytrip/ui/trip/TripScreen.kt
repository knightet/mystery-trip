package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.map.PlaceMap
import com.taetaeso.mysterytrip.ui.map.lines
import com.taetaeso.mysterytrip.ui.map.pins
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.KeywordTags
import com.taetaeso.mysterytrip.ui.parts.LastRideBanner
import com.taetaeso.mysterytrip.ui.parts.LockedCard
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.WaitingScreen
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripViewModel.Work

/** Night on the way to a secret place, day once the traveller is there. */
@Composable
fun TripScreen(code: String, onWayHome: () -> Unit, onFinished: () -> Unit, onGone: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { TripViewModel(app.tripApi, app.diary, app.returnAlert, app.catalog.arrivalRadius, code) }
    val trip = model.trip
    val place = model.place

    val finished = trip?.status == TripStatus.FINISHED && place == null
    LaunchedEffect(finished) { if (finished) onFinished() }

    when {
        trip == null -> SecretTheme(Night) { WaitingScreen(model.failure, onRetry = model::load, onGone = onGone) }
        place == null -> SecretTheme(Night) { OnTheWay(model, trip, onWayHome) }
        else -> Box {
            SecretTheme(Day, darkTop = true) { PlacePage(model, trip, place, onWayHome) }
            if (model.sealed) OpeningSeal(onOpened = model::sealOpened)
        }
    }

    if (trip == null || finished) return
    AskForNotifications()
    var told by rememberSaveable { mutableStateOf(false) }
    if (!told && !model.sealed && trip.returnAlertAt.isPast()) {
        SecretTheme(if (place == null) Night else Day, darkTop = true) {
            TimeToGoDialog(
                trip.leaveLastPlaceBy,
                onLater = { told = true },
                onWayHome = {
                    told = true
                    onWayHome()
                },
            )
        }
    }
}

/** City buses that stop near the next place. A few are enough to look out for. */
@Composable
private fun Buses(numbers: List<String>) {
    if (numbers.isEmpty()) return
    val shown = numbers.take(MOST_BUSES).joinToString(" · ")
    val more = numbers.size - MOST_BUSES
    Text(
        if (more > 0) stringResource(R.string.trip_buses_more, shown, more) else stringResource(R.string.trip_buses, shown),
        style = Lettering.body,
    )
}

private const val MOST_BUSES = 4

@Composable
private fun OnTheWay(model: TripViewModel, trip: TripPublic, onWayHome: () -> Unit) {
    val heading = trip.heading ?: return
    var asking by rememberSaveable { mutableStateOf(false) }
    val idle = model.work == Work.NONE

    ScreenFrame(
        headline = stringResource(R.string.trip_heading, heading.seq),
        note = listOfNotNull(
            heading.name?.let { stringResource(R.string.trip_heading_name, it) },
            stringResource(R.string.trip_planned_arrival, heading.plannedArriveAt.inSeoul()),
        ).joinToString("\n"),
        top = { PlaceMap(trip.pins, lines = trip.lines(model.routes), shopNames = false) },
        buttons = {
            SideButton(stringResource(R.string.trip_skip), { asking = true }, enabled = idle)
            MainButton(stringResource(R.string.trip_arrived), model::arrive, Modifier.weight(1f), enabled = idle)
        },
    ) {
        StepBar(total = trip.steps.size, finished = trip.finishedSteps)
        KeywordTags(heading.tags)
        // Out of Daejeon first; the way to the first place starts where that ride ends.
        if (trip.finishedSteps == 0) {
            trip.outboundBus?.let { RideCard(it) }
            model.course?.bookAhead()?.let { BookAhead(it) }
            DepartureCard(model)
        }
        // The route names the bus to take, so the others are only of use without one.
        val route = model.routes[heading.seq]
        if (route != null) RouteCard(route) else Buses(heading.busNumbers)
        MapHandOffCard(heading, route)
        if (heading.lat != null && heading.lng != null) ArrivalWatch(model)
        FailureText(model.failure)
        LastRideBanner(trip.leaveLastPlaceBy, urgent = trip.returnAlertAt.isPast(), onClick = onWayHome)
        NotificationsOffCard()
        trip.steps.forEach { step ->
            when (step) {
                is TripStep.Revealed -> PlainCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        NumberBadge(step.seq)
                        Text(step.name, Modifier.padding(start = 12.dp), style = Lettering.cardTitle)
                    }
                }
                is TripStep.Locked -> LockedCard(step.seq, name = step.name)
                is TripStep.Open -> Unit // that is what the rest of the screen is about
            }
        }
    }

    if (asking) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.trip_skip_title), style = Lettering.button) },
            text = { Text(stringResource(R.string.trip_skip_text), style = Lettering.body) },
            confirmButton = {
                TextButton({
                    asking = false
                    model.skipStep()
                }) { Text(stringResource(R.string.trip_skip), style = Lettering.cardTitle) }
            },
            dismissButton = {
                TextButton({ asking = false }) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) }
            },
        )
    }
}
