package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.guide.Goal
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * "Where do you start from?" before the first ride. The place typed, or the phone's location when the traveller
 * presses the button for it, goes to the server once and is not kept: not here, not there.
 */
@Composable
fun DepartureCard(model: TripViewModel) {
    // Kept by nothing but this screen, on purpose.
    var words by remember { mutableStateOf("") }
    val here = rememberLocate { model.findDeparture(DepartureRouteRequest.here(it.lat, it.lng)) }
    val start = rememberLocate { model.startGuide(Goal.TERMINAL, it) }
    val locating = here.locating || start.locating
    val busy = model.findingDeparture || locating
    val typed = { if (!busy && words.isNotBlank()) model.findDeparture(DepartureRouteRequest.typed(words)) }

    PlainCard {
        Text(stringResource(R.string.departure_title), style = Lettering.cardTitle)
        Text(stringResource(R.string.departure_note), style = Lettering.note, color = SecretTheme.colors.textSoft)
        OutlinedTextField(
            words,
            { words = it.take(DepartureRouteRequest.MAX_QUERY) },
            Modifier.fillMaxWidth(),
            enabled = !busy,
            textStyle = Lettering.body,
            label = { Text(stringResource(R.string.departure_hint), style = Lettering.note) },
            singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { typed() }),
            shape = RoundedCornerShape(14.dp),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SideButton(stringResource(R.string.departure_find), typed, Modifier.weight(1f), enabled = !busy && words.isNotBlank())
            SideButton(stringResource(R.string.departure_here), here.ask, Modifier.weight(1f), enabled = !busy)
        }
        // Without a ride out of Daejeon the way leads to the first place, and the card below has a button for that.
        if (model.trip?.outboundBus != null) {
            val startText = if (model.guidedBefore(Goal.TERMINAL)) R.string.guide_restart else R.string.guide_start_terminal
            MainButton(stringResource(startText), start.ask, Modifier.fillMaxWidth(), enabled = !busy, note = stringResource(R.string.guide_start_note))
        }
        when {
            locating -> Note(stringResource(R.string.departure_locating))
            model.findingDeparture -> Note(stringResource(R.string.departure_finding))
            here.lost || start.lost -> Note(stringResource(R.string.departure_lost), warning = true)
        }
        FailureText(model.departureFailure)
        model.departure?.let { Way(it) }
    }
}

@Composable
private fun Way(way: DepartureRoute) {
    if (!way.available) {
        Note(stringResource(way.reasonText()), warning = true)
        return
    }
    // The words left in the box may not be where this way starts.
    Note(way.originName?.let { stringResource(R.string.departure_from, it) } ?: stringResource(R.string.departure_from_here))
    way.leaveBy?.let { Text(stringResource(R.string.departure_leave_by, it.inSeoul()), style = Lettering.cardTitle) }
    way.arriveBy?.let {
        val to = way.toTerminal
        // A trip inside Daejeon goes to its first place, which keeps its name until the traveller is there.
        Note(
            if (to != null) stringResource(R.string.departure_arrive_at, terminal(to), it.inSeoul())
            else stringResource(R.string.departure_arrive_first, it.inSeoul()),
        )
    }
    RouteDetails(way.totalMinutes, way.fare, way.legs, way.attribution)
}

/** A line that a screen reader reads out when it changes. */
@Composable
internal fun Note(text: String, warning: Boolean = false) = Text(
    text,
    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    style = Lettering.note,
    color = if (warning) SecretTheme.colors.warning else SecretTheme.colors.textSoft,
)

/** Why there is no way. Only what the traveller can do something about gets words of its own. */
fun DepartureRoute.reasonText(): Int = when (reason) {
    "ORIGIN_NOT_FOUND" -> R.string.departure_not_found
    "TOO_FAR" -> R.string.departure_too_far
    else -> R.string.departure_unavailable
}
