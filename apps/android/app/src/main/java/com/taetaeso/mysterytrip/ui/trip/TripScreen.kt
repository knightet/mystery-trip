package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.guide.GuideScreen
import com.taetaeso.mysterytrip.ui.map.PlaceMap
import com.taetaeso.mysterytrip.ui.map.lines
import com.taetaeso.mysterytrip.ui.map.pins
import com.taetaeso.mysterytrip.ui.map.rememberMapSize
import com.taetaeso.mysterytrip.ui.map.showsPlaces
import com.taetaeso.mysterytrip.ui.map.watchFinger
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.FrameBody
import com.taetaeso.mysterytrip.ui.parts.FrameButtons
import com.taetaeso.mysterytrip.ui.parts.HomeButton
import com.taetaeso.mysterytrip.ui.parts.KeywordTags
import com.taetaeso.mysterytrip.ui.parts.LastRideBanner
import com.taetaeso.mysterytrip.ui.parts.LockedCard
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.WaitingScreen
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripViewModel.Work
import kotlin.math.floor
import kotlinx.coroutines.launch

/** Night on the way to a secret place, day once the traveller is there. */
@Composable
fun TripScreen(code: String, onWayHome: () -> Unit, onFinished: () -> Unit, onGone: () -> Unit, onHome: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { TripViewModel(app.tripApi, app.diary, app.returnAlert, app.catalog.arrivalRadius, code, app.ways) }
    val trip = model.trip
    val place = model.place
    val guide = model.guide

    val finished = trip?.status == TripStatus.FINISHED && place == null
    LaunchedEffect(finished) { if (finished) onFinished() }

    when {
        trip == null -> SecretTheme(Night) { WaitingScreen(model.failure, onRetry = model::load, onGone = onGone) }
        guide != null -> SecretTheme(Night) { GuideScreen(model, trip, guide) }
        place == null -> SecretTheme(Night) { OnTheWay(model, trip, onWayHome, onHome) }
        else -> Box {
            SecretTheme(Day, darkTop = true) { PlacePage(model, trip, place, onWayHome) }
            // The same theme as the page, so that the bars of the phone keep its colours.
            SecretTheme(Day, darkTop = true) {
                HomeButton(
                    onHome,
                    Modifier
                        .align(Alignment.TopStart)
                        .windowInsetsPadding(WindowInsets.safeDrawing)
                        .padding(start = 18.dp, top = 4.dp),
                )
            }
            if (model.sealed) OpeningSeal(onOpened = model::sealOpened)
        }
    }

    if (trip == null || finished) return
    AskForNotifications()
    var told by rememberSaveable { mutableStateOf(false) }
    if (!told && !model.sealed && trip.returnAlertAt.isPast()) {
        SecretTheme(if (place == null) Night else Day, darkTop = true) {
            TimeToGoDialog(
                trip.leaveLastPlaceBy,
                onLater = { told = true },
                onWayHome = {
                    told = true
                    onWayHome()
                },
            )
        }
    }
}

/** City buses that stop near the next place. A few are enough to look out for. */
@Composable
private fun Buses(numbers: List<String>) {
    if (numbers.isEmpty()) return
    val shown = numbers.take(MOST_BUSES).joinToString(" · ")
    val more = numbers.size - MOST_BUSES
    Text(
        if (more > 0) stringResource(R.string.trip_buses_more, shown, more) else stringResource(R.string.trip_buses, shown),
        style = Lettering.body,
    )
}

private const val MOST_BUSES = 4

/**
 * The way to the next place. Below the map, the places already behind lie to the left of it: a swipe to the right
 * looks back, while the map and the buttons stay. There is nothing to the right, as the places ahead are secret.
 */
@Composable
private fun OnTheWay(model: TripViewModel, trip: TripPublic, onWayHome: () -> Unit, onHome: () -> Unit) {
    val heading = trip.heading ?: return
    var asking by rememberSaveable { mutableStateOf(false) }
    val idle = model.work == Work.NONE
    val past = trip.behind
    val pager = rememberPagerState(initialPage = past.size) { past.size + 1 }
    val scope = rememberCoroutineScope()
    // A place just left behind: back to the way ahead.
    LaunchedEffect(past.size) { pager.scrollToPage(past.size) }
    val show: (Int) -> Unit = { page -> scope.launch { pager.animateScrollToPage(page) } }
    val map = rememberMapSize(closes = true)
    // Fills as the traveller gets closer, if the phone may say where it is; half full otherwise.
    val ahead by animateFloatAsState(trip.finishedSteps + (model.wayGone ?: 0.5f), label = "ahead")

    Column(
        Modifier
            .fillMaxSize()
            .background(SecretTheme.colors.background)
            .watchFinger(map)
            .safeDrawingPadding(),
    ) {
        HomeButton(onHome, Modifier.padding(start = 18.dp, top = 4.dp, bottom = 4.dp))
        PlaceMap(
            trip.pins,
            lines = trip.lines(model.routes, model.wayFromHere),
            shopNames = trip.showsPlaces,
            here = model.here,
            size = map,
        )
        // Stays while the pages below turn, and follows the finger: full up to the place looked back at.
        StepBar(
            total = trip.steps.size,
            finished = trip.finishedSteps,
            // The gap below stays put, so what scrolls up under the bar is cut off a little away from it.
            modifier = Modifier.padding(start = 18.dp, end = 18.dp, top = 16.dp, bottom = UNDER_BAR),
            filled = pager.filled(past, ahead),
        )
        HorizontalPager(
            pager,
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .nestedScroll(map.scroll),
            beyondViewportPageCount = 1,
            key = { if (it < past.size) past[it].seq else AHEAD },
            verticalAlignment = Alignment.Top,
        ) { page ->
            val step = past.getOrNull(page)
            if (step != null) PastPlace(step, model.notes[step.seq], model, onBack = { show(past.size) })
            else Heading(model, trip, heading, onWayHome, onPast = { seq -> show(past.indexOfFirst { it.seq == seq }) })
        }
        FrameButtons {
            SideButton(stringResource(R.string.trip_skip), { asking = true }, enabled = idle)
            MainButton(stringResource(R.string.trip_arrived), model::arrive, Modifier.weight(1f), enabled = idle)
        }
    }

    if (asking) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.trip_skip_title), style = Lettering.button) },
            text = { Text(stringResource(R.string.trip_skip_text), style = Lettering.body) },
            confirmButton = {
                TextButton({
                    asking = false
                    model.skipStep()
                }) { Text(stringResource(R.string.trip_skip), style = Lettering.cardTitle) }
            },
            dismissButton = {
                TextButton({ asking = false }) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) }
            },
        )
    }
}

/** The key of the page about the way ahead. Places have positive numbers. */
private const val AHEAD = -1

/** Free space under the step bar, which the pages below do not scroll into. */
private val UNDER_BAR = 12.dp

/** Between that space and the headline of each page below the step bar, at the top of the page. */
internal val BELOW_BAR = 6.dp

/** How much of the step bar to fill where the pages stand now: each past place fills it up to itself. */
private fun PagerState.filled(past: List<TripStep.Revealed>, ahead: Float): Float {
    fun at(page: Int) = past.getOrNull(page)?.seq?.toFloat() ?: ahead
    val position = (currentPage + currentPageOffsetFraction).coerceIn(0f, past.size.toFloat())
    val before = floor(position).toInt()
    return at(before) + (at(before + 1) - at(before)) * (position - before)
}

@Composable
private fun Heading(
    model: TripViewModel,
    trip: TripPublic,
    heading: TripStep.Open,
    onWayHome: () -> Unit,
    onPast: (Int) -> Unit,
) {
    FrameBody(
        headline = stringResource(R.string.trip_heading, heading.seq),
        note = listOfNotNull(
            heading.name?.let { stringResource(R.string.trip_heading_name, it) },
            stringResource(R.string.trip_planned_arrival, heading.plannedArriveAt.inSeoul()),
        ).joinToString("\n"),
        modifier = Modifier.fillMaxSize(),
        topGap = BELOW_BAR,
    ) {
        if (trip.finishedSteps > 0) {
            Text(stringResource(R.string.past_hint), style = Lettering.note, color = SecretTheme.colors.textSoft)
        }
        KeywordTags(heading.tags)
        // Out of Daejeon first; the way to the first place starts where that ride ends.
        if (trip.finishedSteps == 0) {
            trip.outboundBus?.let { RideCard(it) }
            model.course?.bookAhead()?.let { BookAhead(it) }
            DepartureCard(model)
        }
        // The route names the bus to take, so the others are only of use without one.
        if (model.wayAhead == null) Buses(heading.busNumbers)
        RouteCard(model)
        if (heading.lat != null && heading.lng != null) ArrivalWatch(model)
        FailureText(model.failure)
        LastRideBanner(trip.leaveLastPlaceBy, urgent = trip.returnAlertAt.isPast(), onClick = onWayHome)
        NotificationsOffCard()
        trip.steps.forEach { step ->
            when (step) {
                is TripStep.Revealed -> PlainCard(Modifier.clickable { onPast(step.seq) }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        NumberBadge(step.seq)
                        Text(step.name, Modifier.padding(start = 12.dp), style = Lettering.cardTitle)
                    }
                }
                is TripStep.Locked -> LockedCard(step.seq, name = step.name)
                is TripStep.Open -> Unit // that is what the rest of the screen is about
            }
        }
    }
}
