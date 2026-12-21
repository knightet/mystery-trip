package com.taetaeso.mysterytrip.alert

import com.taetaeso.mysterytrip.data.model.TripPublic

/** Tells the traveller when to head home, even while the app is closed. */
interface ReturnAlert {
    /** Call it whenever the trip changes: the server may move the time. */
    fun watch(trip: TripPublic)

    /** The trip is over. */
    fun forget()
}
