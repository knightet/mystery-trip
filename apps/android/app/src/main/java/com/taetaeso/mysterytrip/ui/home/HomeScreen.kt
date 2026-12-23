package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.armTrips
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.leaveIn
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.daysUntil
import com.taetaeso.mysterytrip.ui.trip.finishedSteps
import com.taetaeso.mysterytrip.ui.trip.heading
import java.time.LocalDate
import kotlinx.coroutines.launch

/**
 * Where the app opens: the language, what it is about, the trips to go on with, the way into a new one, the trips
 * planned for later, and the trips that are over. See [homeBlocks] for the upper part.
 *
 * @param onGoOn with the code of a trip that is not over
 * @param onRemember with the code of a trip that is over
 * @param onBooking opens where to buy the tickets
 * @param onDelete with the code of a trip to take off this phone, once the traveller has said yes
 */
@Composable
fun HomeScreen(
    onStart: () -> Unit,
    onGoOn: (String) -> Unit,
    onRemember: (String) -> Unit,
    onBooking: () -> Unit,
    onDelete: (String) -> Unit,
) {
    val app = mysteryTripApp()
    val diary = app.diary
    val today = app.clock.nowInSeoul().toLocalDate()
    val goingOn = diary.goingOn(today)
    val planned = diary.planned(today)
    val scope = rememberCoroutineScope()
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    // The cards of the trips to go on with ask for theirs. A later trip gets the alarm once no sooner one needs it.
    val later = planned.values.flatten()
    LaunchedEffect(later.map { it.code }) { armTrips(later, diary, app.returnAlert, app.tripApi) }
    Column(
        Modifier
            .fillMaxSize()
            .background(SecretTheme.colors.background)
            .verticalScroll(rememberScrollState())
            .safeDrawingPadding()
            .padding(horizontal = 18.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        LanguageSwitch(Modifier.align(Alignment.End))
        Welcome()
        homeBlocks(goingOn, planned).forEach { block ->
            when (block) {
                is HomeBlock.GoingOn -> {
                    Section(stringResource(R.string.home_go_on))
                    block.trips.forEach { trip ->
                        key(trip.code) {
                            GoingOn(
                                trip.code,
                                trip.course?.region ?: trip.region,
                                pastDay = trip.day?.takeIf { it < today },
                                onSeen = { scope.launch { diary.fill(it) } },
                                onDelete = { deleting = trip.code },
                                onGoOn = { onGoOn(trip.code) },
                            )
                        }
                    }
                }
                HomeBlock.NothingToday -> {
                    Section(stringResource(R.string.home_go_on))
                    Nothing(stringResource(R.string.home_none_today))
                }
                HomeBlock.Start -> MainButton(
                    stringResource(R.string.home_start),
                    onStart,
                    Modifier.fillMaxWidth(),
                    note = stringResource(R.string.home_start_note),
                )
                is HomeBlock.Planned -> {
                    Section(stringResource(R.string.home_planned))
                    PlannedTrips(block.days, onOpen = onGoOn, onDelete = { deleting = it })
                }
                HomeBlock.NothingPlanned -> {
                    Section(stringResource(R.string.home_planned))
                    Nothing(stringResource(R.string.home_none_planned))
                }
            }
        }
        Booking(onBooking)
        if (diary.past.isNotEmpty()) {
            Section(stringResource(R.string.home_past))
            PastJourneys(diary.past, onRemember)
        }
        Section(stringResource(R.string.home_how))
        HowItWorks()
    }
    diary.trips.find { it.code == deleting }?.let { trip ->
        AskToDelete(
            trip,
            onYes = {
                deleting = null
                onDelete(trip.code)
            },
            onNo = { deleting = null },
        )
    }
}

@Composable
private fun ColumnScope.Welcome() {
    val colors = SecretTheme.colors
    Image(
        painterResource(R.drawable.logo),
        contentDescription = stringResource(R.string.app_name),
        modifier = Modifier
            .width(160.dp)
            .align(Alignment.CenterHorizontally),
        // The purple of the logo is too dark for the night.
        colorFilter = ColorFilter.tint(colors.accent),
    )
    Column {
        Text(
            stringResource(R.string.home_headline),
            Modifier
                .fillMaxWidth()
                .semantics { heading() },
            style = Lettering.headline,
            color = colors.text,
            textAlign = TextAlign.Center,
        )
        Text(
            stringResource(R.string.home_note),
            Modifier.fillMaxWidth(),
            style = Lettering.note,
            color = colors.textSoft,
            textAlign = TextAlign.Center,
        )
    }
}

/** A group without a trip: fainter than a card with one, and nothing to press. */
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

/** How far the trip has come is asked of the server each time. Going on does not wait for the answer.
 *
 * @param pastDay the day of the trip when it has gone by
 */
@Composable
private fun GoingOn(
    code: String,
    region: String?,
    pastDay: LocalDate?,
    onSeen: (TripPublic) -> Unit,
    onDelete: () -> Unit,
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
        DeleteButton(onDelete, Modifier.align(Alignment.End))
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

/** Trains and intercity buses are best booked before the day. */
@Composable
private fun Booking(onOpen: () -> Unit) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onOpen,
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.home_booking), style = Lettering.cardTitle)
                Text(stringResource(R.string.home_booking_note), style = Lettering.note, color = colors.textSoft)
            }
            Text(stringResource(R.string.home_booking_open), style = Lettering.chip, color = colors.accent)
        }
    }
}

@Composable
internal fun tripTo(region: String): String =
    stringResource(R.string.home_trip_to, mysteryTripApp().catalog.region(region, english = screenLanguage() == "en"))

@Composable
private fun HowItWorks() {
    val steps = listOf(R.string.home_how_1, R.string.home_how_2, R.string.home_how_3, R.string.home_how_4, R.string.home_how_5)
    PlainCard {
        steps.forEachIndexed { index, step ->
            Row(
                Modifier.padding(vertical = 2.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                NumberBadge(index + 1)
                Text(stringResource(step), Modifier.weight(1f), style = Lettering.body)
            }
        }
    }
}

@Composable
private fun Section(text: String) {
    Text(
        text,
        Modifier
            .padding(top = 10.dp)
            .semantics { heading() },
        style = Lettering.cardTitle,
        color = SecretTheme.colors.text,
    )
}
