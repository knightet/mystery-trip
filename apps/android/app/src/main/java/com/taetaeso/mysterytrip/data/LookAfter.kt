package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.alert.ReturnAlert
import java.time.LocalDate

/**
 * What the app does for the trips it keeps when it shows its first screen, where their cards are not: asks the
 * server about each, offers it the alarm, and fills in what an older diary did not know.
 */
suspend fun lookAfterTrips(today: LocalDate, diary: TripDiary, alert: ReturnAlert, api: TripApi) {
    val later = diary.planned(today).values.flatten()
    // As on its card: a trip with every place behind it still has to get home.
    diary.goingOn(today).forEach { kept ->
        attempt {
            val trip = api.getTrip(kept.code)
            if (diary.trips.any { it.code == kept.code }) {
                alert.watch(trip)
                diary.fill(trip)
            }
        }
    }
    armTrips(later, diary, alert, api)
}
