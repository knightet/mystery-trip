package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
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
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.IconTile
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SectionTitle
import com.taetaeso.mysterytrip.ui.parts.ToTopButton
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.launch

/**
 * Where the app opens: the language, what it is about, the way into a new trip, the trips to go on with, the way to
 * the ones planned for later, the trips that are over, how it works, and where to buy tickets. See [homeBlocks] for the upper part.
 *
 * @param onGoOn with the code of a trip that is not over
 * @param onPlanned opens the list of the trips still ahead
 * @param onRemember with the code of a trip that is over
 * @param onBooking opens where to buy the tickets
 * @param onDelete with the code of a trip to take off this phone, once the traveller has said yes
 */
@Composable
fun HomeScreen(
    onStart: () -> Unit,
    onGoOn: (String) -> Unit,
    onPlanned: () -> Unit,
    onRemember: (String) -> Unit,
    onBooking: () -> Unit,
    onDelete: (String) -> Unit,
) {
    val app = mysteryTripApp()
    val diary = app.diary
    val today = app.clock.nowInSeoul().toLocalDate()
    val scope = rememberCoroutineScope()
    val open = remember { OpenRow() }
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    // The cards ask the server about their own trips. The later ones have no card here, so they are asked for.
    val later = diary.planned(today).values.flatten()
    LaunchedEffect(later.map { it.code }) { armTrips(later, diary, app.returnAlert, app.tripApi) }
    val scroll = rememberScrollState()
    Box(
        Modifier
            .fillMaxSize()
            .background(SecretTheme.colors.background)
            // Around the page and not in it, so that nothing scrolls up behind the clock of the phone.
            .safeDrawingPadding(),
    ) {
        Column(
            Modifier
                .fillMaxSize()
                .verticalScroll(scroll)
                .padding(horizontal = 18.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            LanguageSwitch(Modifier.align(Alignment.End))
            Welcome()
            homeBlocks(diary.goingOn(today), later.size).forEach { block ->
                when (block) {
                    HomeBlock.Start -> MainButton(
                        stringResource(R.string.home_start),
                        onStart,
                        Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_hat,
                    )
                    is HomeBlock.GoingOn -> {
                        SectionTitle(stringResource(R.string.home_go_on), R.drawable.ic_go)
                        Text(
                            stringResource(R.string.list_swipe_hint),
                            style = Lettering.note,
                            color = SecretTheme.colors.textSoft,
                        )
                        block.trips.forEach { trip ->
                            key(trip.code) {
                                SwipeRow(
                                    trip.code,
                                    open,
                                    onClick = { onGoOn(trip.code) },
                                    onDelete = { deleting = trip.code },
                                    shape = RoundedCornerShape(20.dp),
                                    background = SecretTheme.colors.background,
                                ) {
                                    GoingOnCard(
                                        trip.code,
                                        trip.course?.region ?: trip.region,
                                        pastDay = trip.day?.takeIf { it < today },
                                        onSeen = { scope.launch { diary.fill(it) } },
                                        onGoOn = { if (open.code == trip.code) open.code = null else onGoOn(trip.code) },
                                    )
                                }
                            }
                        }
                    }
                    HomeBlock.NothingToday -> {
                        SectionTitle(stringResource(R.string.home_go_on), R.drawable.ic_go)
                        EmptyGroup(stringResource(R.string.home_none_today))
                    }
                    is HomeBlock.Planned -> ToList(stringResource(R.string.home_planned), block.count, onPlanned)
                }
            }
            if (diary.past.isNotEmpty()) {
                SectionTitle(stringResource(R.string.home_past), R.drawable.ic_calendar)
                PastJourneys(diary.past, onRemember)
            }
            SectionTitle(stringResource(R.string.home_how), R.drawable.ic_quiz)
            HowItWorks()
            Booking(onBooking)
        }
        ToTopButton(scroll)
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
            Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), tint = colors.accent)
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
        Row(
            Modifier.padding(16.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconTile(R.drawable.ic_ticket)
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.home_booking), style = Lettering.cardTitle)
                Text(stringResource(R.string.home_booking_note).emphasized(), style = Lettering.note, color = colors.textSoft)
            }
            Icon(painterResource(R.drawable.ic_next), stringResource(R.string.home_booking_open), Modifier.size(20.dp), tint = colors.accent)
        }
    }
}

@Composable
internal fun tripTo(region: String): String =
    stringResource(R.string.home_trip_to, mysteryTripApp().catalog.region(region, english = screenLanguage() == "en"))

@Composable
private fun HowItWorks() {
    val steps = listOf(
        R.drawable.ic_pencil to R.string.home_how_1,
        R.drawable.ic_hat to R.string.home_how_2,
        R.drawable.ic_tag to R.string.home_how_3,
        R.drawable.ic_flag to R.string.home_how_4,
        R.drawable.ic_bell to R.string.home_how_5,
    )
    PlainCard {
        steps.forEach { (icon, step) ->
            Row(
                Modifier.padding(vertical = 2.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconTile(icon)
                Text(stringResource(step).emphasized(), Modifier.weight(1f), style = Lettering.body)
            }
        }
    }
}
