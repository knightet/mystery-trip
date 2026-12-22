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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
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
import com.taetaeso.mysterytrip.data.TripDiary.PastTrip
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.finishedSteps
import com.taetaeso.mysterytrip.ui.trip.heading
import java.time.LocalDate

/**
 * Where the app opens: the language, what it is about, the way into a trip, and the trips that are over.
 * There is one trip at a time, so while one is going on it takes the place of the button for a new one.
 *
 * @param onGoOn with the code of the trip going on
 * @param onRemember with the code of a trip that is over
 * @param onBooking opens where to buy the tickets
 */
@Composable
fun HomeScreen(onStart: () -> Unit, onGoOn: (String) -> Unit, onRemember: (String) -> Unit, onBooking: () -> Unit) {
    val diary = mysteryTripApp().diary
    val code = diary.code
    Column(
        Modifier
            .fillMaxSize()
            .background(SecretTheme.colors.background)
            .verticalScroll(rememberScrollState())
            .safeDrawingPadding()
            .padding(horizontal = 18.dp, vertical = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        LanguageSwitch(Modifier.align(Alignment.End))
        Welcome()
        if (code == null) {
            MainButton(
                stringResource(R.string.home_start),
                onStart,
                Modifier.fillMaxWidth(),
                note = stringResource(R.string.home_start_note),
            )
        } else {
            GoingOn(code, diary.course?.region) { onGoOn(code) }
        }
        Booking(onBooking)
        if (diary.past.isNotEmpty()) {
            Section(stringResource(R.string.home_past))
            diary.past.forEach { trip -> Memory(trip) { onRemember(trip.code) } }
        }
        Section(stringResource(R.string.home_how))
        HowItWorks()
    }
}

@Composable
private fun ColumnScope.Welcome() {
    val colors = SecretTheme.colors
    Image(
        painterResource(R.drawable.logo),
        contentDescription = stringResource(R.string.app_name),
        modifier = Modifier
            .width(220.dp)
            .align(Alignment.CenterHorizontally),
        // The purple of the logo is too dark for the night.
        colorFilter = ColorFilter.tint(colors.accent),
    )
    Column(Modifier.padding(bottom = 8.dp)) {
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

/** How far the trip has come is asked of the server each time. Going on does not wait for the answer. */
@Composable
private fun GoingOn(code: String, region: String?, onGoOn: () -> Unit) {
    val app = mysteryTripApp()
    val colors = SecretTheme.colors
    val trip by produceState<TripPublic?>(null, code) {
        attempt {
            val now = app.tripApi.getTrip(code)
            value = now
            app.returnAlert.watch(now)
        }
    }
    PlainCard {
        Text(stringResource(R.string.home_going_on), style = Lettering.chip, color = colors.accent)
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
    return when {
        trip == null -> stringResource(R.string.home_going_on_note)
        heading != null -> stringResource(R.string.trip_heading, heading.seq)
        trip.status == TripStatus.FINISHED -> stringResource(R.string.home_all_passed)
        else -> stringResource(R.string.home_at_place, trip.currentSeq)
    }
}

@Composable
private fun Memory(trip: PastTrip, onOpen: () -> Unit) {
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
                Text(tripTo(trip.region), style = Lettering.cardTitle)
                Text(
                    stringResource(R.string.home_past_note, dayText(LocalDate.parse(trip.date)), trip.visited),
                    style = Lettering.note,
                    color = colors.textSoft,
                )
            }
            FactChip(stringResource(R.string.stamps, trip.stamps))
        }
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
private fun tripTo(region: String): String =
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
