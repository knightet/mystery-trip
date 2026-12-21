package com.taetaeso.mysterytrip.location

import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Where the traveller is, give or take [accuracy] metres. Never store or log it.
 * Not a data class, so that it cannot end up in a message by accident.
 */
class Position(val lat: Double, val lng: Double, val accuracy: Float) {

    /** In metres, as the crow flies. */
    fun distanceTo(lat: Double, lng: Double): Double {
        fun half(from: Double, to: Double) = sin(Math.toRadians(to - from) / 2).pow(2)
        val part = half(this.lat, lat) + cos(Math.toRadians(this.lat)) * cos(Math.toRadians(lat)) * half(this.lng, lng)
        return 2 * EARTH_RADIUS_M * asin(sqrt(part))
    }

    private companion object {
        const val EARTH_RADIUS_M = 6_371_000.0
    }
}
