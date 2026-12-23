package com.taetaeso.mysterytrip.ui.guide

import android.annotation.SuppressLint
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.location.LocationAccess
import com.taetaeso.mysterytrip.location.locationAccess
import com.taetaeso.mysterytrip.location.positions
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.map.KakaoMapView
import com.taetaeso.mysterytrip.ui.map.lines
import com.taetaeso.mysterytrip.ui.map.pins
import com.taetaeso.mysterytrip.ui.map.showsPlaces
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.FrameButtons
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripViewModel
import com.taetaeso.mysterytrip.ui.trip.icon
import com.taetaeso.mysterytrip.ui.trip.name
import com.taetaeso.mysterytrip.ui.trip.rememberArrive
import java.time.format.DateTimeFormatter
import kotlin.time.Duration.Companion.seconds

/**
 * Leads along the way: one thing to do at a time, on the screen and aloud, over a map that moves along. It follows
 * the phone only while it is on the screen, so the screen stays on.
 */
@SuppressLint("MissingPermission") // it ends as soon as the permission is gone
@Composable
fun GuideScreen(model: TripViewModel, trip: TripPublic, guide: Guide) {
    val activity = LocalActivity.current ?: return
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    BackHandler(onBack = model::stopGuide)
    LifecycleResumeEffect(Unit) {
        if (activity.locationAccess != LocationAccess.ALLOWED) model.stopGuide()
        onPauseOrDispose {}
    }
    LaunchedEffect(lifecycle, model) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            if (activity.locationAccess == LocationAccess.ALLOWED) activity.positions(EVERY).collect(model::moved)
        }
    }
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }

    val end = when (guide.goal) {
        Goal.PLACE -> stringResource(R.string.guide_next_place)
        Goal.TERMINAL -> trip.ridesOut.firstOrNull()?.let { terminal(it.fromTerminal) } ?: stringResource(R.string.guide_terminal)
    }
    val cue = guide.cue
    val words = cue.words(end)
    val searching = model.findingWay || model.findingDeparture

    var aloud by rememberSaveable { mutableStateOf(true) }
    val voice = rememberVoice()
    val again = stringResource(R.string.guide_again)
    LaunchedEffect(voice, cue.moment, aloud) { if (aloud) voice.say(words.spoken) else voice.hush() }
    LaunchedEffect(voice, searching) { if (searching && aloud) voice.say(again) }

    Column(
        Modifier
            .fillMaxSize()
            .background(SecretTheme.colors.background)
            .safeDrawingPadding(),
    ) {
        Banner(cue, words, searching)
        LegStrip(guide)
        GuideMap(model, trip, guide, Modifier.weight(1f))
        Row(
            Modifier.padding(start = 18.dp, end = 10.dp, top = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val minutes = guide.track.minutesLeft(guide.along)
            val there = mysteryTripApp().clock.nowInSeoul().plusMinutes(minutes.toLong()).format(HourMinute)
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.guide_arrive_at, there), style = Lettering.headline)
                Text(
                    stringResource(R.string.guide_left_over, duration(minutes), far(guide.track.metresLeft(guide.along))),
                    style = Lettering.body,
                    color = SecretTheme.colors.textSoft,
                )
            }
            IconButton({ aloud = !aloud }) {
                Icon(
                    painterResource(if (aloud) R.drawable.ic_voice else R.drawable.ic_voice_off),
                    stringResource(if (aloud) R.string.guide_mute else R.string.guide_unmute),
                    Modifier.size(24.dp),
                )
            }
        }
        val failure = model.failure ?: if (guide.goal == Goal.PLACE) model.wayFailure else model.departureFailure
        Column(Modifier.padding(horizontal = 18.dp)) {
            FailureText(failure)
            PicturedText(stringResource(R.string.guide_note), R.drawable.ic_lock)
        }
        FrameButtons {
            val idle = model.work == TripViewModel.Work.NONE
            val stop = stringResource(R.string.guide_stop)
            val arrived = stringResource(R.string.trip_arrived)
            val arrive = rememberArrive(model)
            if (guide.goal == Goal.PLACE && model.nearby) {
                SideButton(stop, model::stopGuide)
                MainButton(arrived, arrive, Modifier.weight(1f), enabled = idle)
            } else {
                // In the same place as before the guide, so that a second tap on its button does not open the secret.
                if (guide.goal == Goal.PLACE) SideButton(arrived, arrive, enabled = idle)
                SideButton(stop, model::stopGuide, Modifier.weight(1f))
            }
        }
    }
}

private val EVERY = 2.seconds
private val HourMinute = DateTimeFormatter.ofPattern("HH:mm")

/** What to do now, to be read at a glance: the picture, how far, and what. Below it what comes next. */
@Composable
private fun Banner(cue: Cue, words: CueWords, searching: Boolean) {
    val colors = SecretTheme.colors
    Column(
        Modifier
            .fillMaxWidth()
            .background(colors.accent),
    ) {
        Row(
            Modifier.padding(horizontal = 18.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(painterResource(cue.icon), null, Modifier.size(64.dp), tint = colors.onAccent)
            Column(Modifier.weight(1f)) {
                words.distance?.let { Text(it, style = Lettering.distance, color = colors.onAccent) }
                Text(words.action, style = if (words.distance == null) Lettering.guide else Lettering.headline, color = colors.onAccent)
            }
        }
        val next = words.next
        if (next != null || searching) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .background(colors.accentSoft)
                    .padding(horizontal = 18.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (searching) Note(stringResource(R.string.guide_again), warning = true)
                else if (next != null) {
                    cue.nextIcon?.let { Icon(painterResource(it), null, Modifier.size(22.dp), tint = colors.text) }
                    Text(next, style = Lettering.cardTitle, color = colors.text)
                }
            }
        }
    }
}

/** Every part of the way in one line, with the one being followed lit. */
@Composable
private fun LegStrip(guide: Guide) {
    val legs = guide.track.legs
    if (legs.size < 2) return
    val now = guide.track.legAt(guide.along)
    val colors = SecretTheme.colors
    val list = rememberLazyListState()
    LaunchedEffect(now) { list.animateScrollToItem(now) }
    LazyRow(
        state = list,
        contentPadding = PaddingValues(horizontal = 18.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        itemsIndexed(legs) { index, leg ->
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                if (index > 0) Text("›", style = Lettering.cardTitle, color = colors.textOff)
                val lit = index == now
                Row(
                    Modifier
                        .background(if (lit) colors.accent else colors.quiet, CircleShape)
                        .padding(horizontal = 12.dp, vertical = 5.dp)
                        .semantics(mergeDescendants = true) { selected = lit },
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    val ink = if (lit) colors.onAccent else if (index < now) colors.textOff else colors.text
                    Icon(painterResource(leg.mode.icon), null, Modifier.size(16.dp), tint = ink)
                    Text(stringResource(R.string.route_leg, leg.name(), duration(leg.minutes)), style = Lettering.chip, color = ink)
                }
            }
        }
    }
}

@Composable
private fun GuideMap(model: TripViewModel, trip: TripPublic, guide: Guide, modifier: Modifier) {
    // On the way to the terminal that is where to go, not the place after it.
    val pins = remember(trip, guide.goal) { trip.pins.filterNot { it.ahead && guide.goal == Goal.TERMINAL } }
    val lines = remember(trip, guide.track) { trip.lines(model.routes, guide.track) }
    var broken by remember { mutableStateOf(false) }
    Box(
        modifier
            .fillMaxWidth()
            .background(SecretTheme.colors.quiet),
        contentAlignment = Alignment.Center,
    ) {
        if (mysteryTripApp().hasMap && !broken) {
            // Shops near the end of the way would give a secret place away.
            KakaoMapView(pins, lines, shopNames = trip.showsPlaces || guide.goal == Goal.TERMINAL, model.here, onBroken = { broken = true }, Modifier.fillMaxSize(), follow = true, facing = guide.facing)
        } else {
            Text(
                stringResource(R.string.map_failed),
                Modifier.padding(18.dp),
                style = Lettering.note,
                color = SecretTheme.colors.textSoft,
                textAlign = TextAlign.Center,
            )
        }
    }
}
