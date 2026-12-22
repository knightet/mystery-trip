package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.ui.guide.Track
import com.taetaeso.mysterytrip.ui.trip.heading

data class Spot(val lat: Double, val lng: Double)

/** A piece of the route ahead, along the streets. */
data class Stretch(val spots: List<Spot>, val onFoot: Boolean)

/**
 * What the map shows besides the pins.
 *
 * @param walked where the traveller has been
 * @param ahead the route to the next place. It just ends there: a mark is up to the pins
 * @param dotted only the direction of the next place, for when there is no route
 */
data class Lines(
    val walked: List<Spot> = emptyList(),
    val ahead: List<Stretch> = emptyList(),
    val dotted: Way? = null,
)

/**
 * @param routes what the server told about the way to each step, by its order
 * @param fromHere the way to the open step from where the traveller asked for it. It goes before the one in [routes]
 */
fun TripPublic.lines(routes: Map<Int, StepRoute>, fromHere: StepRoute? = null): Lines {
    val route = (fromHere?.takeIf { it.available } ?: heading?.let { routes[it.seq] })?.takeUnless { it.isEstimate }
    val ahead = route?.legs.orEmpty().map(RouteLeg::stretch)
    return Lines(
        walked = pins.walked(routes),
        ahead = ahead,
        dotted = if (ahead.isEmpty()) way else null,
    )
}

/** While being led along [track]. A straight guess is drawn as well: it is all there is to follow. */
fun TripPublic.lines(routes: Map<Int, StepRoute>, track: Track) =
    Lines(walked = pins.walked(routes), ahead = track.legs.filter { it.path.size > 1 }.map(RouteLeg::stretch))

/** From one visited place to the next: along the route where it is known, straight where it is not. */
fun List<Pin>.walked(routes: Map<Int, StepRoute> = emptyMap()): List<Spot> {
    val visited = filter { it.visited }
    if (visited.size < 2) return emptyList()
    return visited.flatMapIndexed { index, pin ->
        val along = if (index == 0) emptyList() else routes[pin.seq]?.legs.orEmpty().flatMap { it.spots }
        along + Spot(pin.lat, pin.lng)
    }
}

private fun RouteLeg.stretch() = Stretch(spots, onFoot = mode == RouteMode.WALK)

private val RouteLeg.spots: List<Spot> get() = path.map { (lat, lng) -> Spot(lat, lng) }
