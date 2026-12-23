package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.TripDiary.OpenTrip
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.time.LocalDate

/** The trips still ahead, a card for each day. No place is named here, nor anything else that is secret. */
@Composable
internal fun PlannedTrips(days: Map<LocalDate, List<OpenTrip>>, onOpen: (String) -> Unit, onDelete: (String) -> Unit) {
    days.forEach { (day, trips) ->
        PlainCard {
            Text(dayText(day), Modifier.semantics { heading() }, style = Lettering.cardTitle)
            Column {
                trips.forEachIndexed { index, trip ->
                    if (index > 0) HorizontalDivider(color = SecretTheme.colors.line)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            keywords(trip),
                            Modifier
                                .weight(1f)
                                .clickable(role = Role.Button) { onOpen(trip.code) }
                                .heightIn(min = 48.dp)
                                .padding(vertical = 12.dp),
                            style = Lettering.body,
                        )
                        DeleteButton({ onDelete(trip.code) })
                    }
                }
            }
        }
    }
}

/** Region, people, departure and number of stops, as far as they are known. */
@Composable
private fun keywords(trip: OpenTrip): String {
    val region = (trip.course?.region ?: trip.region)
        ?.let { mysteryTripApp().catalog.region(it, english = screenLanguage() == "en") }
    return listOfNotNull(
        region,
        trip.people?.let { stringResource(R.string.home_planned_people, it) },
        trip.departAt?.let { stringResource(R.string.home_planned_leave, it) },
        trip.stops?.let { stringResource(R.string.course_stops, it) },
    ).joinToString(" · ")
}

@Composable
internal fun DeleteButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    TextButton(onClick, modifier) {
        Text(stringResource(R.string.home_delete), style = Lettering.chip, color = SecretTheme.colors.textSoft)
    }
}

/** Deleting cannot be undone, so it is asked about once. */
@Composable
internal fun AskToDelete(trip: OpenTrip, onYes: () -> Unit, onNo: () -> Unit) {
    val day = trip.day
    val region = trip.course?.region ?: trip.region
    val which = listOfNotNull(day?.let { dayText(it) }, region?.let { tripTo(it) }).joinToString(" · ")
    AlertDialog(
        onDismissRequest = onNo,
        title = { Text(stringResource(R.string.delete_ask_title), style = Lettering.button) },
        text = {
            Column {
                Text(which, style = Lettering.cardTitle)
                Text(stringResource(R.string.delete_ask_text), style = Lettering.body)
            }
        },
        confirmButton = {
            TextButton(onYes) { Text(stringResource(R.string.home_delete), style = Lettering.cardTitle) }
        },
        dismissButton = {
            TextButton(onNo) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) }
        },
    )
}
