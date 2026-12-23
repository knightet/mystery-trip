package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.leaveIn
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.daysUntil
import com.taetaeso.mysterytrip.ui.trip.finishedSteps
import com.taetaeso.mysterytrip.ui.trip.heading
import java.time.LocalDate
import kotlinx.coroutines.launch

/**
 * The trips whose day has come.
 *
 * @param onOpen with the code of a trip
 * @param onDelete with the code of a trip to take off this phone, once the traveller has said yes
 */
@Composable
fun GoingOnScreen(onBack: () -> Unit, onStart: () -> Unit, onOpen: (String) -> Unit, onDelete: (String) -> Unit) {
    val app = mysteryTripApp()
    val diary = app.diary
    val today = app.clock.nowInSeoul().toLocalDate()
    val trips = diary.goingOn(today)
    val scope = rememberCoroutineScope()
    TripList(
        stringResource(R.string.home_go_on),
        count = trips.size,
        empty = stringResource(R.string.home_none_today),
        onBack, onStart, onDelete,
    ) { open, ask ->
        trips.forEach { trip ->
            key(trip.code) {
                SwipeRow(
                    trip.code,
                    open,
                    onClick = { onOpen(trip.code) },
                    onDelete = { ask(trip.code) },
                    shape = RoundedCornerShape(20.dp),
                    background = SecretTheme.colors.background,
                ) {
                    GoingOn(
                        trip.code,
                        trip.course?.region ?: trip.region,
                        pastDay = trip.day?.takeIf { it < today },
                        onSeen = { scope.launch { diary.fill(it) } },
                        onGoOn = { if (open.code == trip.code) open.code = null else onOpen(trip.code) },
                    )
                }
            }
        }
    }
}

/** The trips still ahead. See [GoingOnScreen] for the parameters. */
@Composable
fun PlannedScreen(onBack: () -> Unit, onStart: () -> Unit, onOpen: (String) -> Unit, onDelete: (String) -> Unit) {
    val app = mysteryTripApp()
    val days = app.diary.planned(app.clock.nowInSeoul().toLocalDate())
    TripList(
        stringResource(R.string.home_planned),
        count = days.values.sumOf { it.size },
        empty = stringResource(R.string.home_none_planned),
        onBack, onStart, onDelete,
    ) { open, ask -> PlannedTrips(days, open, onOpen, ask) }
}

/**
 * A list of trips whose rows slide to delete. Without a trip it says so and offers to start one.
 *
 * @param rows draws the trips, given which row is open and how to ask about deleting one
 */
@Composable
private fun TripList(
    title: String,
    count: Int,
    empty: String,
    onBack: () -> Unit,
    onStart: () -> Unit,
    onDelete: (String) -> Unit,
    rows: @Composable (OpenRow, (String) -> Unit) -> Unit,
) {
    val diary = mysteryTripApp().diary
    val open = remember { OpenRow() }
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    val start: @Composable RowScope.() -> Unit = {
        if (count == 0) {
            MainButton(
                stringResource(R.string.home_start),
                onStart,
                Modifier.weight(1f),
                note = stringResource(R.string.home_start_note),
            )
        }
    }
    ScreenFrame(
        headline = stringResource(R.string.home_month_trips, count),
        title = title,
        onBack = onBack,
        note = if (count == 0) null else stringResource(R.string.list_swipe_hint),
        buttons = start,
    ) {
        if (count == 0) Nothing(empty) else rows(open) { deleting = it }
    }
    diary.trips.find { it.code == deleting }?.let { trip ->
        AskToDelete(
            trip,
            onYes = {
                deleting = null
                open.code = null
                onDelete(trip.code)
            },
            onNo = {
                deleting = null
                open.code = null
            },
        )
    }
}

/** A list without a trip: fainter than a card with one, and nothing to press. */
@Composable
private fun Nothing(text: String) {
    val colors = SecretTheme.colors
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.background,
        contentColor = colors.textSoft,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Text(text, Modifier.padding(horizontal = 16.dp, vertical = 12.dp), style = Lettering.note)
    }
}

/**
 * How far the trip has come is asked of the server each time. Going on does not wait for the answer.
 *
 * @param pastDay the day of the trip when it has gone by
 */
@Composable
private fun GoingOn(
    code: String,
    region: String?,
    pastDay: LocalDate?,
    onSeen: (TripPublic) -> Unit,
    onGoOn: () -> Unit,
) {
    val app = mysteryTripApp()
    val colors = SecretTheme.colors
    val trip by produceState<TripPublic?>(null, code) {
        attempt {
            val now = app.tripApi.getTrip(code)
            value = now
            app.returnAlert.watch(now)
            onSeen(now)
        }
    }
    PlainCard {
        val label = stringResource(R.string.home_going_on)
        Text(
            if (pastDay == null) label else stringResource(R.string.home_leave_on, label, dayText(pastDay)),
            style = Lettering.chip,
            color = colors.accent,
        )
        if (region != null) Text(tripTo(region), style = Lettering.button)
        Text(progress(trip), style = Lettering.note, color = colors.textSoft)
        trip.let {
            if (it == null) Spacer(Modifier.height(5.dp)) else StepBar(total = it.steps.size, finished = it.finishedSteps)
        }
        MainButton(
            stringResource(R.string.home_go_on),
            onGoOn,
            Modifier
                .fillMaxWidth()
                .padding(top = 4.dp),
        )
    }
}

@Composable
private fun progress(trip: TripPublic?): String {
    val heading = trip?.heading
    val days = trip?.daysUntil(mysteryTripApp().clock.nowInSeoul().toLocalDate()) ?: 0
    return when {
        trip == null -> stringResource(R.string.home_going_on_note)
        days > 0 -> stringResource(R.string.home_leave_on, dayText(LocalDate.parse(trip.tripDate)), leaveIn(days))
        heading != null -> stringResource(R.string.trip_heading, heading.seq)
        trip.status == TripStatus.FINISHED -> stringResource(R.string.home_all_passed)
        else -> stringResource(R.string.home_at_place, trip.currentSeq)
    }
}
