package com.taetaeso.mysterytrip.alert

import com.taetaeso.mysterytrip.data.model.TripPublic
import java.time.Clock
import java.time.Instant

/**
 * There may be several trips but there is one alarm. It goes to the trip that has to head home next, so looking at
 * a trip planned for a later day leaves the alarm of today alone.
 */
class OneAlarm(private val phone: Phone, private val clock: Clock) : ReturnAlert {

    /** The alarm that was asked for: for which trip, and when. */
    data class Waking(val code: String, val at: Instant)

    /** What the phone has to do for it. */
    interface Phone {
        /** Kept while the app is closed. */
        var waking: Waking?

        /** Sets the alarm, in place of the one before. */
        fun wake(trip: TripPublic)

        fun cancel()

        /** Takes away what was said about the trip [code]. */
        fun dismiss(code: String)
    }

    override fun watch(trip: TripPublic) {
        val now = clock.instant()
        val at = trip.returnAlertAt.toInstant()
        // Too late for an alarm. The trip screen says so by itself.
        if (at <= now) return
        val set = phone.waking
        if (set != null && set.code != trip.shareCode && set.at > now && set.at < at) return
        phone.wake(trip)
        phone.waking = Waking(trip.shareCode, at)
    }

    override fun forget(code: String) {
        phone.dismiss(code)
        // With nothing noted down, an alarm can only be one set by an older version of the app, for its one trip.
        val waking = phone.waking
        if (waking != null && waking.code != code) return
        phone.cancel()
        phone.waking = null
    }
}
