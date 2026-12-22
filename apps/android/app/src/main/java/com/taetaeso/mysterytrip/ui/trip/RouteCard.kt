package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** What to walk and what to ride to the next place. Where to get off for good is left out by the server. */
@Composable
fun RouteCard(route: StepRoute) {
    PlainCard {
        Text(stringResource(R.string.route_title), style = Lettering.chip, color = SecretTheme.colors.accent)
        RouteDetails(route.totalMinutes, route.fare, route.legs, route.attribution)
    }
}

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
private fun RouteLeg.name(): String {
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
