package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.StepBar
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.leaveIn
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.daysUntil
import com.taetaeso.mysterytrip.ui.trip.finishedSteps
import com.taetaeso.mysterytrip.ui.trip.heading
import java.time.LocalDate

/**
 * How far the trip has come is asked of the server each time. Going on does not wait for the answer.
 *
 * @param pastDay the day of the trip when it has gone by
 */
@Composable
internal fun GoingOnCard(
    code: String,
    region: String?,
    pastDay: LocalDate?,
    onSeen: (TripPublic) -> Unit,
    onGoOn: () -> Unit,
) {
    val app = mysteryTripApp()
    val colors = SecretTheme.colors
    val trip by produceState<TripPublic?>(null, code) {
        attempt {
            val now = app.tripApi.getTrip(code)
            value = now
            // It may have been deleted while the server was being asked.
            if (app.diary.trips.any { it.code == code }) app.returnAlert.watch(now)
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
