package com.taetaeso.mysterytrip.ui.guide

import android.annotation.SuppressLint
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.TripPublic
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
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.Note
import com.taetaeso.mysterytrip.ui.trip.TripViewModel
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
        Goal.TERMINAL -> model.departure?.toTerminal?.let { terminal(it) } ?: stringResource(R.string.guide_terminal)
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
        Row(
            Modifier
                .fillMaxWidth()
                .padding(18.dp),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(painterResource(cue.icon), null, Modifier.size(52.dp), tint = SecretTheme.colors.accent)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(words.headline, style = Lettering.guide)
                words.detail?.let { Text(it, style = Lettering.body, color = SecretTheme.colors.textSoft) }
                if (searching) Note(again, warning = true)
            }
        }
        GuideMap(model, trip, guide, Modifier.weight(1f))
        Row(
            Modifier.padding(start = 18.dp, end = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val left = stringResource(R.string.guide_left_over, duration(guide.track.minutesLeft(guide.along)), far(guide.track.metresLeft(guide.along)))
            Text(left, Modifier.weight(1f), style = Lettering.cardTitle)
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
            Text(stringResource(R.string.guide_note), style = Lettering.note, color = SecretTheme.colors.textSoft)
        }
        FrameButtons {
            SideButton(stringResource(R.string.guide_stop), model::stopGuide, Modifier.weight(1f))
            if (guide.goal == Goal.PLACE) {
                MainButton(stringResource(R.string.trip_arrived), model::arrive, Modifier.weight(1f), enabled = model.work == TripViewModel.Work.NONE)
            }
        }
    }
}

private val EVERY = 2.seconds

@Composable
private fun GuideMap(model: TripViewModel, trip: TripPublic, guide: Guide, modifier: Modifier) {
    val pins = remember(trip) { trip.pins }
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
