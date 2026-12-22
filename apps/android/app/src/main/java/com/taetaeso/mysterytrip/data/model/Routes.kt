package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * How to get to the step that is open. It has no name for where it ends, not even of the last stop to get off at.
 * Only for the screen it was asked for: what a route service answers must not be stored.
 *
 * @param reason why there is none. This and [provider] are text because the app only passes them by
 * @param attribution who has to be named next to the route
 */
@Serializable
data class StepRoute(
    val seq: Int,
    val available: Boolean,
    val reason: String? = null,
    val provider: String,
    val attribution: String?,
    @SerialName("total_minutes") val totalMinutes: Int?,
    val fare: Int?,
    val legs: List<RouteLeg>,
) {
    /** Only a guess at the time to walk there. Its path is a straight line, not a way anyone could follow. */
    val isEstimate: Boolean get() = provider == "ESTIMATE"
}

/**
 * Where the phone is, for the way from there to the open step. The server finds the way and forgets it.
 * Not a data class, so that it cannot end up in a message by accident.
 */
@Serializable
class StepRouteRequest(val lat: Double, val lng: Double)

/**
 * One spot, where the traveller starts or wants to go: what they typed (at most [MAX_QUERY] letters), or where the phone is. Only one of
 * the two is sent. The server finds the way and forgets it.
 */
@Serializable
data class DepartureRouteRequest(
    val query: String? = null,
    val lat: Double? = null,
    val lng: Double? = null,
) {
    /** Without what is in it, so that it cannot end up in a message by accident. */
    override fun toString() = "DepartureRouteRequest"

    companion object {
        const val MAX_QUERY = 60

        fun typed(words: String) = DepartureRouteRequest(query = words.trim().take(MAX_QUERY))
        fun here(lat: Double, lng: Double) = DepartureRouteRequest(lat = lat, lng = lng)
    }
}

/**
 * From where the traveller starts to the first ride ([toTerminal]), or to the first place of a trip without rides,
 * which it does not name. Shown once and never stored, like [StepRoute].
 *
 * @param originName the place the server found for what was typed, so the traveller can check it
 * @param arriveBy be there by then
 * @param leaveBy leave the starting point by then
 */
@Serializable
data class DepartureRoute(
    val available: Boolean,
    val reason: String? = null,
    val provider: String,
    val attribution: String?,
    @SerialName("total_minutes") val totalMinutes: Int?,
    val fare: Int?,
    val legs: List<RouteLeg>,
    @SerialName("origin_name") val originName: String?,
    @SerialName("to_terminal") val toTerminal: String?,
    @SerialName("arrive_by") val arriveBy: ServerTime?,
    @SerialName("leave_by") val leaveBy: ServerTime?,
) {
    /** Only a guess at the time. Its path is a straight line. */
    val isEstimate: Boolean get() = provider == "ESTIMATE"
}

@Serializable
enum class RouteMode { WALK, BUS, SUBWAY, TRAIN }

/** @param path points along the way, each as latitude and longitude */
@Serializable
data class RouteLeg(
    val mode: RouteMode,
    val minutes: Int,
    @SerialName("distance_m") val distanceM: Int,
    val line: String? = null,
    @SerialName("board_stop") val boardStop: String? = null,
    val stops: Int? = null,
    @SerialName("headway_min") val headwayMin: Int? = null,
    val path: List<List<Double>>,
)
