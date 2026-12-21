package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary

/**
 * A place that may be on the map: its name is out already.
 * The step the traveller is heading to has a position as well, but never becomes a pin.
 */
data class Pin(val seq: Int, val name: String, val lat: Double, val lng: Double, val visited: Boolean)

val TripPublic.pins: List<Pin>
    get() = steps.filterIsInstance<TripStep.Revealed>()
        .mapNotNull { pin(it.seq, it.name, it.lat, it.lng, visited = it.arrivedAt != null) }

val TripSummary.pins: List<Pin>
    get() = steps.sortedBy { it.seq }
        .mapNotNull { pin(it.seq, it.name, it.lat, it.lng, visited = it.arrivedAt != null) }

/** Which way to go, and nothing more: the end of it has no name and gets no mark on the map. */
data class Way(val fromLat: Double, val fromLng: Double, val toLat: Double, val toLng: Double)

/** From the last place visited to the one ahead. Null on the way to the first one, as nothing says where that begins. */
val TripPublic.way: Way?
    get() {
        val from = pins.lastOrNull { it.visited } ?: return null
        val ahead = steps.filterIsInstance<TripStep.Open>().firstOrNull() ?: return null
        return Way(from.lat, from.lng, ahead.lat ?: return null, ahead.lng ?: return null)
    }

private fun pin(seq: Int, name: String, lat: Double?, lng: Double?, visited: Boolean): Pin? =
    if (lat == null || lng == null) null else Pin(seq, name, lat, lng, visited)
