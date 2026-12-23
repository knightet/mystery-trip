package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.layout.RowScope
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/**
 * The trips still ahead. Its rows slide to delete. Without a trip it says so and offers to start one.
 *
 * @param onOpen with the code of a trip
 * @param onDelete with the code of a trip to take off this phone, once the traveller has said yes
 */
@Composable
fun PlannedScreen(onBack: () -> Unit, onStart: () -> Unit, onOpen: (String) -> Unit, onDelete: (String) -> Unit) {
    val app = mysteryTripApp()
    val diary = app.diary
    val days = diary.planned(app.clock.nowInSeoul().toLocalDate())
    val count = days.values.sumOf { it.size }
    val open = remember { OpenRow() }
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    val start: @Composable RowScope.() -> Unit = {
        if (count == 0) {
            MainButton(
                stringResource(R.string.home_start),
                onStart,
                Modifier.weight(1f),
                note = stringResource(R.string.home_start_note),
            )
        }
    }
    ScreenFrame(
        headline = stringResource(R.string.home_month_trips, count),
        title = stringResource(R.string.home_planned),
        onBack = onBack,
        note = if (count == 0) null else stringResource(R.string.list_swipe_hint),
        buttons = start,
    ) {
        if (count == 0) {
            EmptyGroup(stringResource(R.string.home_none_planned))
        } else {
            PlannedTrips(days, open, onOpen) { deleting = it }
        }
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
