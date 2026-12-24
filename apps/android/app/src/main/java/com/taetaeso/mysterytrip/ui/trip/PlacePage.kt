package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.coerceAtLeast
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.LastRideBanner
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StampCount
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.PhotoShade
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripViewModel.Work

/** The place the traveller has arrived at: its name, and missions nobody has to do. */
@Composable
fun PlacePage(model: TripViewModel, trip: TripPublic, place: TripStep.Revealed, onWayHome: () -> Unit) {
    val colors = SecretTheme.colors
    val sides = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)
    val photo = placePhoto(place.photoUrl)
    // Large enough to enjoy, while the first mission still shows below it.
    val photoHeight = if (place.photoUrl == null) null else {
        (LocalConfiguration.current.screenHeightDp * PHOTO_SHARE).dp.coerceAtLeast(HeaderHeight)
    }
    val statusBar = with(LocalDensity.current) { WindowInsets.safeDrawing.getTop(this).toDp() }
    Column(
        Modifier
            .fillMaxSize()
            .background(colors.background)
            // It stays where it is and the page slides over it, so its lowest part is always under the page.
            .then(
                if (photoHeight == null) Modifier
                else Modifier.photoBehind(photo, statusBar + photoHeight + SheetOverlap),
            )
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)),
    ) {
        // Stays when the rest scrolls, so the white icons of the status bar can always be read.
        Spacer(
            Modifier
                .fillMaxWidth()
                .windowInsetsTopHeight(WindowInsets.safeDrawing)
                .then(if (photoHeight == null) Modifier.background(colors.secret) else Modifier),
        )
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState()),
        ) {
            NameHeader(place, photoHeight, credit = photo != null)
            Column(
                Modifier
                    .offset(y = -SheetOverlap)
                    .fillMaxWidth()
                    .background(colors.background, RoundedCornerShape(topStart = SheetOverlap, topEnd = SheetOverlap))
                    .windowInsetsPadding(sides)
                    .padding(start = 18.dp, end = 18.dp, top = 20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                place.alightStop?.let { FactChip(stringResource(R.string.place_alight_stop, it)) }
                StampCount(trip.stamps)
                if (place.status == StepStatus.ARRIVED && place.missions.isNotEmpty()) {
                    val how = if (place.missions.size > 1) R.string.mission_choose else R.string.mission_optional
                    Text(stringResource(how), style = Lettering.body)
                }
                place.missions.forEach { mission ->
                    MissionCard(mission, model, open = place.status == StepStatus.ARRIVED)
                }
                // It leads out of the app, so the missions come first.
                KakaoMapButton(place, trip.region)
                LastRideBanner(trip.leaveLastPlaceBy, urgent = trip.returnAlertAt.isPast(), onClick = onWayHome)
                if (!model.sealed) ChangeButton(model, trip)
            }
        }
        var asking by rememberSaveable { mutableStateOf(false) }
        if (asking) {
            AlertDialog(
                onDismissRequest = { asking = false },
                title = { Text(stringResource(R.string.mission_skip_title), style = Lettering.button) },
                text = { Text(stringResource(R.string.mission_skip_text), style = Lettering.body) },
                confirmButton = {
                    TextButton({
                        asking = false
                        model.skipStep()
                    }) { Text(stringResource(R.string.mission_skip_yes), style = Lettering.cardTitle) }
                },
                dismissButton = {
                    TextButton({ asking = false }) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) }
                },
            )
        }
        // What went wrong with a mission is said on its card. The rest is said here, where it can be seen without scrolling.
        if (model.failure != null && place.missions.none { it.missionId == model.sent }) {
            Box(
                Modifier
                    .windowInsetsPadding(sides)
                    .padding(start = 18.dp, end = 18.dp, top = 12.dp),
            ) { FailureText(model.failure) }
        }
        // Whoever is writing an answer wants to send it. The button to move on would be the only one above the keyboard.
        val writing = WindowInsets.ime.getBottom(LocalDensity.current) > 0
        if (!writing) Row(
            Modifier
                .windowInsetsPadding(sides)
                .padding(horizontal = 18.dp, vertical = 12.dp),
        ) {
            val idle = model.work == Work.NONE
            // A trip can also end before its last place, when it is time to go home.
            val last = place.seq == trip.steps.size || trip.status == TripStatus.FINISHED
            val next = stringResource(if (last) R.string.place_finish else R.string.place_next)
            if (place.status == StepStatus.ARRIVED && place.missions.isEmpty()) {
                MainButton(next, model::skipStep, Modifier.weight(1f), enabled = idle)
            } else if (place.status == StepStatus.ARRIVED) {
                // Missions left behind cannot be done later, so a slip of the thumb should not end them.
                SideButton(next, { asking = true }, Modifier.weight(1f), enabled = idle)
            } else {
                MainButton(next, model::goOn, Modifier.weight(1f), enabled = idle)
            }
        }
    }
}

private val SheetOverlap = 24.dp
private val HeaderHeight = 170.dp

/** How much of the height of the screen a photo of the place takes, without the status bar. */
private const val PHOTO_SHARE = 0.4f

/**
 * @param photoHeight how much of the photo behind the page to leave free. Null without a photo
 * @param credit whether the photo is there, which has to say who took it
 */
@Composable
private fun NameHeader(place: TripStep.Revealed, photoHeight: Dp?, credit: Boolean) {
    val colors = SecretTheme.colors
    Column(
        Modifier
            .fillMaxWidth()
            .then(
                if (photoHeight == null) Modifier.background(Brush.verticalGradient(listOf(colors.secret, colors.text)))
                else Modifier,
            )
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
            .heightIn(min = photoHeight ?: HeaderHeight)
            // A name of two lines must not push the text behind the home button.
            .padding(start = 18.dp, end = 18.dp, top = 52.dp, bottom = 20.dp + SheetOverlap),
        verticalArrangement = Arrangement.Bottom,
    ) {
        Column(
            if (credit) Modifier.background(PhotoShade, RoundedCornerShape(14.dp)).padding(horizontal = 14.dp, vertical = 10.dp)
            else Modifier,
        ) {
            Text(stringResource(R.string.place_revealed, place.seq), style = Lettering.cardTitle, color = colors.onSecret)
            Text(place.name, Modifier.semantics { heading() }, style = Lettering.placeName, color = colors.onSecret)
            Text(place.tags.joinToString("  ") { "#$it" }, style = Lettering.note, color = colors.onSecret)
            if (credit) {
                Text(stringResource(R.string.place_photo_by), style = Lettering.chip, color = colors.onSecret)
            }
        }
    }
}
