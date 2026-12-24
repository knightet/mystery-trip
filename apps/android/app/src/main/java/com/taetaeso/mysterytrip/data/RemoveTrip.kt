package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.model.TripStatus

/**
 * Takes the trip [code] off this phone, with its alarm. The one alarm may now be free, so the trips that are left
 * are asked for again: the next of them to head home gets it. One the server cannot tell about just now gets it
 * the next time it is on the screen.
 */
suspend fun removeTrip(code: String, diary: TripDiary, alert: ReturnAlert, api: TripApi) {
    alert.forget(code)
    diary.forget(code)
    armTrips(diary.trips, diary, alert, api)
}

/**
 * Offers the alarm to each of [trips]. A trip that was deleted while the server was being asked about it is left
 * alone, and so is one that is over.
 */
suspend fun armTrips(trips: List<TripDiary.OpenTrip>, diary: TripDiary, alert: ReturnAlert, api: TripApi) {
    trips.forEach { kept ->
        attempt {
            val trip = api.getTrip(kept.code)
            val stillKept = diary.trips.any { it.code == kept.code }
            if (stillKept && trip.status != TripStatus.FINISHED) alert.watch(trip)
        }
    }
}
