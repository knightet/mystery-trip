package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** A spot the traveller chose. The server uses it to reckon the times and forgets it. */
@Serializable
class MapPoint(val lat: Double, val lng: Double)

/** Places to start from or to come back to, for what was typed or for where the phone is. */
@Serializable
data class BasePlaces(val reason: String? = null, val places: List<BasePlace>)

/**
 * @param region null when no trip can start there yet
 * @param nearby only without a region: the nearest places a trip can start from. Null from an older server or on an island
 */
@Serializable
data class BasePlace(
    val name: String,
    val address: String,
    val region: String?,
    val lat: Double,
    val lng: Double,
    val nearby: List<NearbyStart>? = null,
)

/** @param km in a straight line. Getting to [terminal] is up to the traveller and not part of the trip */
@Serializable
data class NearbyStart(val region: String, val terminal: String, val km: Int)

/**
 * One ride by bus or train between two regions. A trip has none, one, or two of them each way: two when it changes
 * in Daejeon.
 *
 * @param arriveAt null only for the ride home of a server that does not send the list of rides
 * @param bookingSites official places to buy this ticket ahead. Empty: only at the counter. Null: no need to, or an
 * older server
 */
@Serializable
data class Ride(
    val mode: String,
    @SerialName("from_terminal") val fromTerminal: String,
    @SerialName("to_terminal") val toTerminal: String,
    @SerialName("depart_at") val departAt: ServerTime,
    @SerialName("arrive_at") val arriveAt: ServerTime?,
    val fare: Int?,
    @SerialName("booking_sites") val bookingSites: List<BookingSite>? = null,
)

/**
 * From the last ride home ([fromTerminal]), or from the last place of a trip without one, to where the traveller
 * wants to be. Shown once and never stored, like [StepRoute].
 *
 * @param departAt when that ride gets in
 */
@Serializable
data class ReturnRoute(
    val available: Boolean,
    val reason: String? = null,
    val provider: String,
    val attribution: String?,
    @SerialName("total_minutes") val totalMinutes: Int?,
    val fare: Int?,
    val legs: List<RouteLeg>,
    @SerialName("dest_name") val destName: String?,
    @SerialName("from_terminal") val fromTerminal: String?,
    @SerialName("depart_at") val departAt: ServerTime?,
    @SerialName("arrive_at") val arriveAt: ServerTime?,
)
