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
