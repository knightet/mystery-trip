package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.ui.guide.Goal
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.delay
import kotlin.time.Duration.Companion.milliseconds

/**
 * What to walk and what to ride to the next place. Where to get off for good is left out by the server.
 * It starts at the last place visited until the traveller asks for the way from where they are.
 */
@Composable
fun RouteCard(model: TripViewModel) {
    val here = rememberLocate { model.findWayFromHere(it) }
    val start = rememberLocate { model.startGuide(Goal.PLACE, it) }
    val locating = here.locating || start.locating
    val busy = model.findingWay || locating
    val fromHere = model.wayFromHere
    val route = model.wayAhead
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
        val title = if (fromHere?.available == true) R.string.route_title_here else R.string.route_title
        Text(stringResource(title), style = Lettering.chip, color = SecretTheme.colors.accent)
        if (route != null) RouteDetails(route.totalMinutes, route.fare, route.legs, route.attribution)
        val startText = if (model.guidedBefore(Goal.PLACE)) R.string.guide_restart else R.string.guide_start
        MainButton(stringResource(startText), start.ask, Modifier.fillMaxWidth(), enabled = !busy, note = stringResource(R.string.guide_start_note))
        SideButton(
            stringResource(if (fromHere == null) R.string.route_from_here else R.string.route_again),
            here.ask,
            Modifier.fillMaxWidth(),
            enabled = !busy,
        )
        when {
            locating -> Note(stringResource(R.string.departure_locating))
            model.findingWay -> Note(stringResource(R.string.departure_finding))
            here.lost || start.lost -> Note(stringResource(R.string.route_lost), warning = true)
            fromHere?.available == false -> Note(stringResource(fromHere.reasonText()), warning = true)
            else -> Note(stringResource(R.string.route_here_note))
        }
        FailureText(model.wayFailure)
    }
}

/** Until the map has its place on the screen. */
private val SETTLED = 150.milliseconds

/** Why there is no way from where the traveller is. */
fun StepRoute.reasonText(): Int = if (reason == "TOO_FAR") R.string.route_too_far else R.string.route_unavailable

/** How long, how much, and each part of the way, for a card that has its own title. */
@Composable
fun RouteDetails(totalMinutes: Int?, fare: Int?, legs: List<RouteLeg>, attribution: String?) {
    val facts = listOfNotNull(
        totalMinutes?.let { stringResource(R.string.about, duration(it)) },
        fare?.takeIf { it > 0 }?.let { stringResource(R.string.per_person, won(it)) },
    )
    if (facts.isNotEmpty()) Text(facts.joinToString(" · "), style = Lettering.cardTitle)
    legs.forEach { Leg(it) }
    attribution?.let { Text(it, style = Lettering.note, color = SecretTheme.colors.textSoft) }
}

@Composable
private fun Leg(leg: RouteLeg) {
    val stop = leg.boardStop
    val facts = listOfNotNull(
        duration(leg.minutes),
        stringResource(R.string.route_metres, leg.distanceM).takeIf { leg.mode == RouteMode.WALK },
        leg.stops?.let { stringResource(R.string.route_stops, it) },
        leg.headwayMin?.let { stringResource(R.string.route_headway, it) },
    )
    Row(
        Modifier.semantics(mergeDescendants = true) {},
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FactChip(leg.name())
        Column(Modifier.weight(1f)) {
            if (stop != null) Text(stringResource(R.string.route_board, stop), style = Lettering.body)
            Text(facts.joinToString(" · "), style = Lettering.note, color = SecretTheme.colors.textSoft)
        }
    }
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
