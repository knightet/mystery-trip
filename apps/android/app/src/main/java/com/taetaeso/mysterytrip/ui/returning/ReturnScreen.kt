package com.taetaeso.mysterytrip.ui.returning

import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.CourseCard
import com.taetaeso.mysterytrip.data.model.ReturnRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.OnRail
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.StageText
import com.taetaeso.mysterytrip.ui.parts.WaitingScreen
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.start.BaseField
import com.taetaeso.mysterytrip.ui.start.BasePicker
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.BookAhead
import com.taetaeso.mysterytrip.ui.trip.Note
import com.taetaeso.mysterytrip.ui.trip.RideText
import com.taetaeso.mysterytrip.ui.trip.RouteDetails
import com.taetaeso.mysterytrip.ui.trip.changeText
import com.taetaeso.mysterytrip.ui.trip.secretsLeft

/** When to leave for home. Opens after the last place, or earlier from the banner. */
@Composable
fun ReturnScreen(code: String, onBack: () -> Unit, onFinished: () -> Unit, onGone: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { ReturnViewModel(app.tripApi, app.returnAlert, code, app.bases) }
    val trip = model.trip

    LaunchedEffect(model.over) { if (model.over) onFinished() }

    if (trip == null) {
        WaitingScreen(model.failure, onRetry = model::load, onGone = onGone)
    } else {
        WayHome(model, trip, app.diary.course(code), onBack)
    }
}

@Composable
private fun WayHome(model: ReturnViewModel, trip: TripPublic, course: CourseCard?, onBack: () -> Unit) {
    val left = trip.secretsLeft
    val done = trip.status == TripStatus.FINISHED
    val late = trip.returnAlertAt.isPast()
    var asking by rememberSaveable { mutableStateOf(false) }

    ScreenFrame(
        title = stringResource(R.string.return_title),
        onBack = onBack,
        headline = stringResource(
            when {
                done -> R.string.return_headline_done
                late -> R.string.return_headline_late
                else -> R.string.return_headline_early
            },
        ),
        note = if (left == 0) null else stringResource(R.string.return_left, left),
        buttons = {
            val end = { if (left == 0) model.finish() else asking = true }
            val endText = stringResource(R.string.return_next)
            if (done || late) {
                MainButton(endText, end, Modifier.weight(1f), enabled = !model.working)
            } else {
                // Most have only come to see the times.
                SideButton(endText, end, enabled = !model.working)
                MainButton(stringResource(R.string.return_back), onBack, Modifier.weight(1f))
            }
        },
    ) {
        PlainCard {
            val planned = trip.earlierLeave
            val ride = trip.ridesHome.firstOrNull()
            if (planned == null || ride == null) {
                Fact(stringResource(R.string.return_leave_by), trip.leaveLastPlaceBy.inSeoul())
            } else {
                Text(stringResource(R.string.return_leave_when), style = Lettering.chip, color = SecretTheme.colors.accent)
                Fact(stringResource(R.string.return_leave_planned, ride.departAt.inSeoul()), planned.inSeoul())
                Fact(stringResource(R.string.return_leave_last), trip.leaveLastPlaceBy.inSeoul())
            }
            // The ride has its own card. A trip from before the server sent it still has the time.
            course?.returnTime?.takeIf { trip.ridesHome.isEmpty() }?.let {
                HorizontalDivider()
                Fact(stringResource(R.string.return_ride), it.inSeoul())
            }
        }
        PlainCard {
            Text(stringResource(R.string.return_way), style = Lettering.chip, color = SecretTheme.colors.accent)
            trip.ridesHome.forEachIndexed { index, ride ->
                OnRail(R.drawable.ic_ride, last = false) {
                    changeText(trip.ridesHome.getOrNull(index - 1), ride)?.let { Note(it) }
                    RideText(ride)
                    if (!ride.departAt.isPast()) BookAhead(ride)
                }
            }
            OnRail(R.drawable.ic_home, last = true) { LastStretch(model, trip) }
        }
        FailureText(model.failure)
    }

    if (asking) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.return_ask_title), style = Lettering.button) },
            text = { Text(stringResource(R.string.return_ask_text, left), style = Lettering.body) },
            confirmButton = {
                TextButton({
                    asking = false
                    model.finish()
                }) { Text(stringResource(R.string.return_next), style = Lettering.cardTitle) }
            },
            dismissButton = {
                TextButton({ asking = false }) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) }
            },
        )
    }
}

/** From the last ride, or the last place, to where the traveller chose to come back to. */
@Composable
private fun LastStretch(model: ReturnViewModel, trip: TripPublic) {
    var choosing by rememberSaveable { mutableStateOf(false) }
    val way = model.way
    StageText(stringResource(R.string.return_home), way?.arriveAt?.let { stringResource(R.string.ride_arrives, it.inSeoul()) })
    BaseField(
        stringResource(R.string.end_base),
        model.end?.takeIf { it.spot != null },
        R.drawable.ic_find,
        empty = stringResource(R.string.base_choose),
    ) { if (!model.findingWay) choosing = true }
    when {
        model.findingWay -> Note(stringResource(R.string.departure_finding))
        way?.available == true -> RouteDetails(way.totalMinutes, way.fare, way.legs, way.attribution, stringResource(R.string.end_base))
        way != null -> Note(stringResource(way.reasonText()), warning = way.reason != "NO_ORIGIN")
    }
    FailureText(model.wayFailure)
    if (model.wayFailure != null) SideButton(stringResource(R.string.route_again), model::findWay, Modifier.fillMaxWidth())
    if (choosing) {
        BasePicker(stringResource(R.string.end_base), only = trip.endRegion, onClose = { choosing = false }, onPick = model::endAt)
    }
}

/** Why there is no way home. Only what the traveller can do something about gets words of its own. */
fun ReturnRoute.reasonText(): Int = when (reason) {
    "NO_ORIGIN" -> R.string.return_no_origin
    "TOO_FAR" -> R.string.return_too_far
    else -> R.string.return_unavailable
}

@Composable
private fun Fact(name: String, value: String) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Text(name, Modifier.weight(1f), style = Lettering.body, color = SecretTheme.colors.textSoft)
        Text(value, style = Lettering.cardTitle)
    }
}
