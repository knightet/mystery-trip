package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Where the app opens: the language, what it is about, the ways to the trips that are not over, the way into a new
 * one, and the trips that are over. See [homeBlocks] for the upper part.
 *
 * @param onGoingOn opens the list of the trips whose day has come
 * @param onPlanned opens the list of the trips still ahead
 * @param onRemember with the code of a trip that is over
 * @param onBooking opens where to buy the tickets
 */
@Composable
fun HomeScreen(
    onStart: () -> Unit,
    onGoingOn: () -> Unit,
    onPlanned: () -> Unit,
    onRemember: (String) -> Unit,
    onBooking: () -> Unit,
) {
    val app = mysteryTripApp()
    val diary = app.diary
    val today = app.clock.nowInSeoul().toLocalDate()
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
        homeBlocks(diary.goingOn(today).size, diary.planned(today).values.sumOf { it.size }).forEach { block ->
            when (block) {
                is HomeBlock.GoingOn -> ToList(stringResource(R.string.home_go_on), block.count, onGoingOn)
                is HomeBlock.Planned -> ToList(stringResource(R.string.home_planned), block.count, onPlanned)
                HomeBlock.Start -> MainButton(
                    stringResource(R.string.home_start),
                    onStart,
                    Modifier.fillMaxWidth(),
                    note = stringResource(R.string.home_start_note),
                )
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
}

/** The way to a list of trips, with how many are in it. It opens with none too. */
@Composable
private fun ToList(name: String, count: Int, onOpen: () -> Unit) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onOpen,
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(name, Modifier.weight(1f), style = Lettering.cardTitle)
            Text(stringResource(R.string.home_count, count), style = Lettering.body, color = colors.textSoft)
            // The back arrow turned round: there is no other chevron.
            Icon(
                painterResource(R.drawable.ic_back),
                contentDescription = null,
                modifier = Modifier
                    .size(16.dp)
                    .rotate(180f),
                tint = colors.textSoft,
            )
        }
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
