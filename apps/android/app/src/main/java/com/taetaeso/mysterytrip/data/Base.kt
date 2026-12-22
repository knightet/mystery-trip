package com.taetaeso.mysterytrip.data

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.taetaeso.mysterytrip.data.model.BasePlace
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.MapPoint

/**
 * Where a trip starts or ends: a [region], and a [spot] in it once the traveller has chosen one. Without a spot the
 * times count from the first ride and to the last one.
 *
 * Not a data class, so that it cannot end up in a message by accident.
 */
class Base(val region: String, val name: String? = null, val spot: MapPoint? = null) {

    /** To ask the server for the way from or to here. Null without a spot. */
    val request: DepartureRouteRequest? get() = spot?.let { DepartureRouteRequest.here(it.lat, it.lng) }

    companion object {
        /** Where every trip started before it could be chosen. */
        val Usual = Base("대전")

        /** Null when no trip can start there yet. */
        fun at(place: BasePlace): Base? = place.region?.let { Base(it, place.name, MapPoint(place.lat, place.lng)) }
    }
}

/**
 * Where the trip going on starts and ends. Only in memory and only for one trip: it may be somebody's home, and the
 * names come from Kakao, whose answers nobody may store. Once the app is closed it has to be chosen again.
 */
class BaseMemory {

    private class Kept(val code: String, val start: Base, val end: Base)

    private var kept by mutableStateOf<Kept?>(null)

    private fun of(code: String) = kept?.takeIf { it.code == code }

    fun start(code: String): Base? = of(code)?.start
    fun end(code: String): Base? = of(code)?.end

    fun keep(code: String, start: Base = this.start(code) ?: Base.Usual, end: Base = this.end(code) ?: Base.Usual) {
        kept = Kept(code, start, end)
    }

    fun forget(code: String) {
        if (kept?.code == code) kept = null
    }
}
