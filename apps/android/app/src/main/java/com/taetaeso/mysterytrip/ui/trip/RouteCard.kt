package com.taetaeso.mysterytrip.ui.trip

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.ui.guide.Goal
import com.taetaeso.mysterytrip.ui.parts.CardLabel
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.FrameButtons
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.OnRail
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StageText
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay

/**
 * What to walk and what to ride to the next place. Where to get off for good is left out by the server.
 * It starts at the last place visited until the traveller asks for the way from where they are.
 */
@Composable
fun RouteCard(model: TripViewModel) {
    // An answer may bring the map in above, which pushes this card out of sight.
    val card = remember { BringIntoViewRequester() }
    var waiting by remember { mutableStateOf(false) }
    LaunchedEffect(model.findingWay) {
        if (model.findingWay) waiting = true
        else if (waiting) {
            waiting = false
            delay(SETTLED)
            card.bringIntoView()
        }
    }
    PlainCard(Modifier.bringIntoViewRequester(card)) {
        val title = if (model.wayFromHere?.available == true) R.string.route_title_here else R.string.route_title
        CardLabel(stringResource(title), R.drawable.ic_go)
        WayToPlace(model)
    }
}

/**
 * What to press on the way. Being led there comes first; once the place is within reach, opening it does. Above the
 * buttons it says what the search for the way came to, as the card about it may be out of sight.
 */
@Composable
fun GoButtons(model: TripViewModel, trip: TripPublic) {
    val rides = trip.ridesOut
    val goal = if (trip.finishedSteps == 0 && rides.isNotEmpty() && stageNow(rides) == 0) Goal.TERMINAL else Goal.PLACE
    val start = rememberLocate { model.startGuide(goal, it) }
    val searching = model.findingWay || model.findingDeparture
    val refused = if (goal == Goal.TERMINAL) model.guideRefused?.reasonText() else model.wayFromHere?.takeIf { !it.available }?.reasonText()
    // Kept away from the page above, whose last line is often cut off right here.
    Column(Modifier.padding(start = 18.dp, end = 18.dp, top = ABOVE_BUTTONS)) {
        when {
            start.locating -> Note(stringResource(R.string.departure_locating))
            searching -> Note(stringResource(R.string.departure_finding))
            start.lost -> Note(stringResource(R.string.route_lost), warning = true)
            refused != null -> Note(stringResource(refused), warning = true)
        }
        FailureText(model.wayFailure)
        FailureText(model.failure)
    }
    FrameButtons {
        val idle = model.work == TripViewModel.Work.NONE
        val guideText = stringResource(if (model.guidedBefore(goal)) R.string.guide_restart else R.string.guide_start)
        val arrived = stringResource(R.string.trip_arrived)
        val arrive = rememberArrive(model)
        if (model.nearby) {
            MainButton(arrived, arrive, Modifier.weight(1f), enabled = idle)
        } else {
            SideButton(arrived, arrive, enabled = idle)
            MainButton(guideText, start.ask, Modifier.weight(1f), enabled = !searching && !start.locating, icon = R.drawable.ic_go)
        }
    }
}

/** The way to the open step, for a card or a stage that has its own title. */
@Composable
fun WayToPlace(model: TripViewModel) {
    val here = rememberLocate { model.findWayFromHere(it) }
    val busy = model.findingWay || here.locating
    val fromHere = model.wayFromHere
    val route = model.wayAhead
    if (route != null) RouteDetails(route.totalMinutes, route.fare, route.legs, route.attribution, stringResource(R.string.route_end_place))
    when {
        here.locating -> Note(stringResource(R.string.departure_locating))
        here.lost -> Note(stringResource(R.string.route_lost), warning = true)
    }
    // With a way to follow, looking for another is not what comes next, so it looks like less.
    if (route != null) {
        TextButton(here.ask, enabled = !busy) { Text(stringResource(R.string.route_again), style = Lettering.cardTitle) }
    } else {
        SideButton(
            stringResource(if (fromHere == null) R.string.route_from_here else R.string.route_again),
            here.ask,
            Modifier.fillMaxWidth(),
            enabled = !busy,
            icon = R.drawable.ic_here,
        )
    }
}

/** Between the page and what is below it. */
internal val ABOVE_BUTTONS = 10.dp

/** Until the map has its place on the screen. */
private val SETTLED = 150.milliseconds

/** Why there is no way from where the traveller is. */
fun StepRoute.reasonText(): Int = if (reason == "TOO_FAR") R.string.route_too_far else R.string.route_unavailable

/**
 * How long, how much, and each part of the way in order, for a card that has its own title.
 *
 * @param end what to call the end of the way: never by its name while that is a secret
 */
@Composable
fun RouteDetails(totalMinutes: Int?, fare: Int?, legs: List<RouteLeg>, attribution: String?, end: String) {
    val facts = listOfNotNull(
        totalMinutes?.let { stringResource(R.string.about, duration(it)) },
        fare?.takeIf { it > 0 }?.let { stringResource(R.string.per_person, won(it)) },
    )
    if (facts.isNotEmpty()) Text(facts.joinToString(" · "), style = Lettering.keyword)
    if (legs.isNotEmpty()) {
        Column {
            legs.forEach { Leg(it) }
            OnRail(R.drawable.ic_flag, last = true, circle = LegCircle) { Text(end, style = Lettering.body) }
        }
    }
    attribution?.let { Text(it, style = Lettering.note, color = SecretTheme.colors.textSoft) }
}

private val LegCircle = 28.dp

@Composable
private fun Leg(leg: RouteLeg) {
    val facts = listOfNotNull(
        leg.boardStop?.let { stringResource(R.string.route_board, it) },
        stringResource(R.string.route_metres, leg.distanceM).takeIf { leg.mode == RouteMode.WALK },
        leg.stops?.let { stringResource(R.string.route_stops, it) },
        leg.headwayMin?.let { stringResource(R.string.route_headway, it) },
    )
    OnRail(leg.mode.icon, last = false, Modifier.semantics(mergeDescendants = true) {}, circle = LegCircle) {
        StageText(stringResource(R.string.route_leg, leg.name(), duration(leg.minutes)), facts.joinToString(" · ").ifEmpty { null })
    }
}

@get:DrawableRes
val RouteMode.icon: Int
    get() = when (this) {
        RouteMode.WALK -> R.drawable.ic_walk
        RouteMode.BUS -> R.drawable.ic_bus
        RouteMode.SUBWAY -> R.drawable.ic_subway
        RouteMode.TRAIN -> R.drawable.ic_train
    }

@Composable
fun RouteLeg.name(): String {
    val line = line
    return when {
        mode == RouteMode.WALK -> stringResource(R.string.route_walk)
        mode == RouteMode.BUS && line != null -> stringResource(R.string.route_bus_line, line)
        line != null -> line
        mode == RouteMode.BUS -> stringResource(R.string.route_bus)
        mode == RouteMode.SUBWAY -> stringResource(R.string.route_subway)
        else -> stringResource(R.string.route_train)
    }
}
