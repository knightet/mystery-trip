package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class Intensity { HARD, NORMAL, RELAXED }

@Serializable
enum class RevealMode { FULL, PARTIAL, RANDOM }

@Serializable
data class GenerateRequest(
    @SerialName("male_count") val maleCount: Int,
    @SerialName("female_count") val femaleCount: Int,
    @SerialName("budget_per_person") val budgetPerPerson: Int,
    @SerialName("trip_date") val tripDate: String,
    @SerialName("depart_after") val departAfter: ServerTime,
    @SerialName("return_by") val returnBy: ServerTime,
    val intensity: Intensity,
    @SerialName("reveal_mode") val revealMode: RevealMode,
    val seed: Int? = null,
    val lang: String = "ko",
    @SerialName("start_region") val startRegion: String? = null,
    @SerialName("end_region") val endRegion: String? = null,
    @SerialName("start_point") val startPoint: MapPoint? = null,
    @SerialName("end_point") val endPoint: MapPoint? = null,
    /** On a redraw, the courses just shown, so the server offers others. */
    @SerialName("redraw_of") val redrawOf: String? = null,
)

@Serializable
data class GenerateResponse(
    @SerialName("generation_id") val generationId: String,
    @SerialName("reveal_mode") val revealMode: RevealMode,
    val cards: List<CourseCard>,
    val attempts: Int,
    val fallback: Boolean,
)

/**
 * One of the three candidate courses. What it tells about the places depends on the reveal mode:
 * FULL sends [places], PARTIAL sends [categorySequence], RANDOM sends neither.
 * A null here means the server did not tell us, so the screen must not fill it in.
 */
@Serializable
data class CourseCard(
    val index: Int,
    val title: String,
    val region: String,
    val places: List<CardPlace>? = null,
    @SerialName("category_sequence") val categorySequence: List<String>? = null,
    val cost: CardCost,
    @SerialName("duration_min") val durationMin: Int,
    @SerialName("depart_terminal") val departTerminal: String,
    @SerialName("outbound_bus") val outboundBus: OutboundBus?,
    @SerialName("outbound_rides") val outboundRides: List<Ride>? = null,
    @SerialName("return_rides") val returnRides: List<Ride>? = null,
    @SerialName("return_time") val returnTime: ServerTime?,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("return_alert_at") val returnAlertAt: ServerTime,
    @SerialName("booking_recommended") val bookingRecommended: Boolean,
    @SerialName("risk_flags") val riskFlags: List<String>,
    @SerialName("transit_is_estimate") val transitIsEstimate: Boolean,
)

@Serializable
data class CardPlace(
    val seq: Int,
    @SerialName("place_id") val placeId: String,
    val name: String,
    val category: String,
    @SerialName("stay_min") val stayMin: Int,
)

/** Won per person. The budget is held against [transit] alone. [total] adds admission; food is never part of it. */
@Serializable
data class CardCost(
    val transit: Int,
    val admission: Int,
    val total: Int,
    @SerialName("is_estimate") val isEstimate: Boolean,
)

/** @param bookingSites official places to buy this ticket ahead. Empty: buy it at the counter */
@Serializable
data class OutboundBus(
    val mode: String,
    @SerialName("from_terminal") val fromTerminal: String,
    @SerialName("to_terminal") val toTerminal: String,
    @SerialName("depart_at") val departAt: ServerTime,
    @SerialName("arrive_at") val arriveAt: ServerTime,
    val fare: Int,
    @SerialName("booking_sites") val bookingSites: List<BookingSite> = emptyList(),
)

/**
 * An official ticket site. Its address is always https.
 * @param fromStation what the site calls the terminal, which is not what we call it
 * @param prefilled the address opens with the stations, the day and the hour filled in
 */
@Serializable
data class BookingSite(
    @SerialName("site_name") val siteName: String,
    val url: String,
    @SerialName("from_station") val fromStation: String? = null,
    @SerialName("to_station") val toStation: String? = null,
    val prefilled: Boolean = false,
)
