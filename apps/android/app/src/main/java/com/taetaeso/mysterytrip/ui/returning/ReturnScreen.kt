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
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.WaitingScreen
import com.taetaeso.mysterytrip.ui.parts.isPast
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.RideCard
import com.taetaeso.mysterytrip.ui.trip.secretsLeft

/** When to leave for home. Opens after the last place, or earlier from the banner. */
@Composable
fun ReturnScreen(code: String, onBack: () -> Unit, onFinished: () -> Unit, onGone: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { ReturnViewModel(app.tripApi, app.returnAlert, code) }
    val trip = model.trip

    LaunchedEffect(model.over) { if (model.over) onFinished() }

    if (trip == null) {
        WaitingScreen(model.failure, onRetry = model::load, onGone = onGone)
    } else {
        WayHome(model, trip, app.diary.course, onBack)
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
            MainButton(
                stringResource(R.string.return_next),
                { if (left == 0) model.finish() else asking = true },
                Modifier.weight(1f),
                enabled = !model.working,
            )
        },
    ) {
        PlainCard {
            Fact(stringResource(R.string.return_leave_by), trip.leaveLastPlaceBy.inSeoul())
            // The ride has its own card. A trip from before the server sent it still has the time.
            course?.returnTime?.takeIf { trip.returnBus == null }?.let {
                HorizontalDivider()
                Fact(stringResource(R.string.return_ride), it.inSeoul())
            }
        }
        trip.returnBus?.let { RideCard(it) }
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
