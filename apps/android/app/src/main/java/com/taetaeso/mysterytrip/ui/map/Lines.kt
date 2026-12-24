package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripSummary
import com.taetaeso.mysterytrip.ui.guide.Track
import com.taetaeso.mysterytrip.ui.trip.heading

data class Spot(val lat: Double, val lng: Double)

/** A piece of the route ahead, along the streets. */
data class Stretch(val spots: List<Spot>, val onFoot: Boolean)

/**
 * What the map shows besides the pins.
 *
 * @param walked where the traveller has been, along the streets, a piece for each place gone to
 * @param order from one visited place to the next where the way is not known. Never to be taken for the way itself
 * @param ahead the route to the next place. Its end is [goal]
 * @param dotted only the direction of the next place, for when there is no route
 */
data class Lines(
    val walked: List<List<Spot>> = emptyList(),
    val order: List<Way> = emptyList(),
    val ahead: List<Stretch> = emptyList(),
    val dotted: Way? = null,
) {
    /** Where the way ahead ends. It is on the map already, so a mark there gives nothing away: it has no name. */
    val goal: Spot? get() = ahead.lastOrNull { it.spots.isNotEmpty() }?.spots?.last() ?: dotted?.let { Spot(it.toLat, it.toLng) }
}

/** The one mark for where to go: the place itself on a trip that shows it, or else the bare end of the way. */
fun Lines.bareGoal(pins: List<Pin>): Spot? = goal.takeIf { pins.none(Pin::ahead) }

/**
 * @param routes what the server told about the way to each step, by its order
 * @param fromHere the way to the open step from where the traveller asked for it. It goes before the one in [routes]
 */
fun TripPublic.lines(routes: Map<Int, StepRoute>, fromHere: StepRoute? = null): Lines {
    val route = (fromHere?.takeIf { it.available } ?: heading?.let { routes[it.seq] })?.takeUnless { it.isEstimate }
    val ahead = route?.legs.orEmpty().map(RouteLeg::stretch)
    return pins.lines(routes).copy(
        ahead = ahead,
        dotted = if (ahead.isEmpty()) way else null,
    )
}

/** Before the first ride, along [legs] to it. */
fun TripPublic.lines(routes: Map<Int, StepRoute>, legs: List<RouteLeg>) = pins.lines(routes).copy(ahead = legs.map(RouteLeg::stretch))

/** While being led along [track]. A straight guess is drawn as well: it is all there is to follow. */
fun TripPublic.lines(routes: Map<Int, StepRoute>, track: Track) =
    pins.lines(routes).copy(ahead = track.legs.filter { it.path.size > 1 }.map(RouteLeg::stretch))

/** From one visited place to the next: along the route where it is known, only the order where it is not. */
fun List<Pin>.lines(routes: Map<Int, StepRoute> = emptyMap()): Lines {
    val walked = mutableListOf<List<Spot>>()
    val order = mutableListOf<Way>()
    filter { it.visited }.zipWithNext { from, to ->
        val along = routes[to.seq]?.takeUnless { it.isEstimate }?.legs.orEmpty().flatMap { it.spots }
        if (along.isEmpty()) order += Way(from.lat, from.lng, to.lat, to.lng)
        else walked += listOf(Spot(from.lat, from.lng)) + along + Spot(to.lat, to.lng)
    }
    return Lines(walked, order)
}

/**
 * Through the whole course. A way in [routes] began at the last place visited, so it only fits between two places that
 * were both visited. Next to a place passed by there is just the order.
 */
fun TripSummary.lines(routes: Map<Int, StepRoute>): Lines {
    val gone = steps.sortedBy { it.seq }.zipWithNext()
        .filter { (from, to) -> from.arrivedAt != null && to.arrivedAt != null }
        .map { (_, to) -> to.seq }
    return pins.lines(routes.filterKeys { it in gone })
}

private fun RouteLeg.stretch() = Stretch(spots, onFoot = mode == RouteMode.WALK)

private val RouteLeg.spots: List<Spot> get() = path.map { (lat, lng) -> Spot(lat, lng) }
