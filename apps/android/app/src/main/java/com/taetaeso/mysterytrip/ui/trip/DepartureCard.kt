package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.Ride
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.OnRail
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StageText
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.start.BaseField
import com.taetaeso.mysterytrip.ui.start.BasePicker
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Which stage before the first place it is time for: 0 to the first ride, then one for each ride, then the way to
 * the place. Without rides there is only stage 0.
 *
 * @param left for each ride, whether it has set off
 * @param arrived for each ride, whether it has got in
 */
fun stageAt(left: List<Boolean>, arrived: List<Boolean>): Int {
    if (left.firstOrNull() != true) return 0
    val riding = arrived.indexOf(false)
    return if (riding < 0) left.size + 1 else riding + 1
}

@Composable
fun stageNow(rides: List<Ride>): Int =
    stageAt(rides.map { it.departAt.isPast() }, rides.map { (it.arriveAt ?: it.departAt).isPast() })

/**
 * Everything from the start to the first place, one stage below the other. The stage it is time for is lit and open;
 * the others open with a tap. The button for it is at the bottom of the screen, see [GoButtons].
 */
@Composable
fun JourneyCard(model: TripViewModel, trip: TripPublic) {
    val rides = trip.ridesOut
    val now = stageNow(rides)
    var open by rememberSaveable(now) { mutableIntStateOf(now) }
    PlainCard {
        Text(stringResource(R.string.journey_title), style = Lettering.chip, color = SecretTheme.colors.accent)
        val book = model.course?.bookAhead()
        val stage: @Composable (Int, Int, Boolean, @Composable () -> Unit, @Composable () -> Unit) -> Unit = { index, icon, last, head, body ->
            OnRail(icon, last, Modifier.clickable(enabled = open != index) { open = index }, lit = index == now) {
                head()
                if (open == index) body()
            }
        }
        stage(0, R.drawable.ic_walk, rides.isEmpty(), { StartText(model, rides.firstOrNull()) }) { StartBody(model, trip, rides.firstOrNull()) }
        rides.forEachIndexed { index, ride ->
            stage(index + 1, R.drawable.ic_ride, false, {
                changeText(rides.getOrNull(index - 1), ride)?.let { Note(it) }
                RideText(ride)
                if (index == 0 && book != null && open != 1) Text(stringResource(R.string.course_book_ahead), style = Lettering.chip, color = SecretTheme.colors.accent)
            }) { if (index == 0 && book != null) BookAhead(book) }
        }
        if (rides.isNotEmpty()) {
            stage(rides.size + 1, R.drawable.ic_flag, true, {
                StageText(stringResource(R.string.journey_place), model.wayAhead?.totalMinutes?.let { stringResource(R.string.about, duration(it)) })
            }) { WayToPlace(model) }
        }
    }
}

@Composable
private fun StartText(model: TripViewModel, first: Ride?) {
    val way = model.departure?.takeIf { it.available }
    val leaveBy = way?.leaveBy
    StageText(
        if (first == null) stringResource(R.string.journey_place) else stringResource(R.string.journey_terminal, terminal(first.fromTerminal)),
        when {
            leaveBy != null -> stringResource(R.string.departure_leave_by, leaveBy.inSeoul())
            model.start?.spot == null -> stringResource(R.string.journey_choose)
            else -> null
        },
    )
}

/** Where the traveller starts and the way from there. */
@Composable
private fun StartBody(model: TripViewModel, trip: TripPublic, first: Ride?) {
    var choosing by rememberSaveable { mutableStateOf(false) }
    val busy = model.findingDeparture || model.findingWay
    val fromHere = model.wayFromHere?.takeIf { first == null }
    val way = model.departure

    BaseField(
        stringResource(R.string.start_base),
        model.start?.takeIf { it.spot != null },
        R.drawable.ic_find,
        empty = stringResource(R.string.base_choose),
    ) { if (!busy) choosing = true }
    if (model.findingDeparture) Note(stringResource(R.string.departure_finding))
    else if (way?.available == false) Note(stringResource(way.reasonText()), warning = true)
    FailureText(model.departureFailure)
    if (model.departureFailure != null && !busy) {
        SideButton(stringResource(R.string.route_again), model::findFromStart, Modifier.fillMaxWidth())
    }
    when {
        fromHere?.available == true -> {
            Note(stringResource(R.string.route_title_here))
            RouteDetails(fromHere.totalMinutes, fromHere.fare, fromHere.legs, fromHere.attribution, stringResource(R.string.route_end_place))
        }
        way?.available == true ->
            RouteDetails(way.totalMinutes, way.fare, way.legs, way.attribution, endOf(way))
    }

    if (choosing) {
        BasePicker(stringResource(R.string.start_base), only = trip.startRegion, onClose = { choosing = false }, onPick = model::startFrom)
    }
}

/** A trip without rides goes straight to its first place, which keeps its name until the traveller is there. */
@Composable
private fun endOf(way: DepartureRoute): String {
    val to = way.toTerminal?.let { terminal(it) } ?: stringResource(R.string.route_end_place)
    return way.arriveBy?.let { stringResource(R.string.departure_arrive_at, to, it.inSeoul()) } ?: to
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
