package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonContentPolymorphicSerializer
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

@Serializable
enum class TripStatus { READY, IN_PROGRESS, FINISHED }

@Serializable
enum class StepStatus { LOCKED, OPEN, ARRIVED, DONE, SKIPPED }

@Serializable
data class TripCreateRequest(
    @SerialName("generation_id") val generationId: String,
    @SerialName("plan_index") val planIndex: Int,
    @SerialName("reveal_mode") val revealMode: RevealMode,
)

@Serializable
data class TripCreateResponse(
    @SerialName("share_code") val shareCode: String,
    val trip: TripPublic,
)

@Serializable
data class TripPublic(
    @SerialName("share_code") val shareCode: String,
    @SerialName("trip_date") val tripDate: String,
    @SerialName("reveal_mode") val revealMode: RevealMode,
    val region: String,
    val status: TripStatus,
    @SerialName("current_seq") val currentSeq: Int,
    val steps: List<TripStep>,
    val stamps: Int,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("return_alert_at") val returnAlertAt: ServerTime,
    /** The first ride, away from where the trip starts. None for a trip that stays in that region. */
    @SerialName("outbound_bus") val outboundBus: OutboundBus? = null,
    /** The ride away from the region of the trip. None for a trip that ends in that region. */
    @SerialName("return_bus") val returnBus: ReturnBus? = null,
    @SerialName("outbound_rides") val outboundRides: List<Ride>? = null,
    @SerialName("return_rides") val returnRides: List<Ride>? = null,
    @SerialName("start_region") val startRegion: String = "대전",
    @SerialName("end_region") val endRegion: String = "대전",
    /** When to leave the last place for the planned ride home. None without a ride, and from an older server. */
    @SerialName("planned_leave_at") val plannedLeaveAt: ServerTime? = null,
    /** The plan can be changed by talking about it now. Never with an older server. */
    @SerialName("can_chat") val canChat: Boolean = false,
) {
    /**
     * [plannedLeaveAt] when it is before [leaveLastPlaceBy], which counts on the last ride that is home in time.
     * Null when both are about the same ride.
     */
    val earlierLeave: ServerTime?
        get() = plannedLeaveAt?.takeIf { it < leaveLastPlaceBy }

    /** Every ride before the first place, in order. An older server told only the first one. */
    val ridesOut: List<Ride>
        get() = outboundRides
            ?: listOfNotNull(outboundBus?.run { Ride(mode, fromTerminal, toTerminal, departAt, arriveAt, fare) })

    /** Every ride after the last place, in order. */
    val ridesHome: List<Ride>
        get() = returnRides
            ?: listOfNotNull(returnBus?.run { Ride(mode, fromTerminal, toTerminal, plannedDepartAt, null, fare) })
}

/**
 * The ride home: the one the trip is planned around. Leaving the last place by [TripPublic.plannedLeaveAt] makes it.
 * @param fare for one, when the server knows it
 */
@Serializable
data class ReturnBus(
    val mode: String,
    @SerialName("from_terminal") val fromTerminal: String,
    @SerialName("to_terminal") val toTerminal: String,
    @SerialName("planned_depart_at") val plannedDepartAt: ServerTime,
    val fare: Int?,
)

/**
 * A stop of the trip, as much of it as the server lets us know.
 * Each stage is its own type, so code holding a [Locked] or [Open] step has no name to leak.
 */
@Serializable(with = TripStepSerializer::class)
sealed interface TripStep {
    val seq: Int
    val status: StepStatus

    /** @param name only when the trip shows its places from the start */
    @Serializable
    data class Locked(
        override val seq: Int,
        override val status: StepStatus = StepStatus.LOCKED,
        val name: String? = null,
    ) : TripStep

    /**
     * On the way: tags and a position.
     * @param name only when the trip shows its places from the start
     * @param busNumbers city buses that stop near the place. Empty when the server knows of none
     */
    @Serializable
    data class Open(
        override val seq: Int,
        override val status: StepStatus = StepStatus.OPEN,
        val tags: List<String>,
        @SerialName("planned_arrive_at") val plannedArriveAt: ServerTime,
        val lat: Double?,
        val lng: Double?,
        val name: String? = null,
        @SerialName("bus_numbers") val busNumbers: List<String> = emptyList(),
    ) : TripStep

    /** Arrived, done or skipped: the name and the missions are out. */
    @Serializable
    data class Revealed(
        override val seq: Int,
        override val status: StepStatus,
        val tags: List<String>,
        @SerialName("planned_arrive_at") val plannedArriveAt: ServerTime,
        val name: String,
        val lat: Double?,
        val lng: Double?,
        @SerialName("alight_stop") val alightStop: String?,
        @SerialName("kakao_place_url") val kakaoPlaceUrl: String?,
        val missions: List<Mission>,
        @SerialName("mission_result") val missionResult: MissionResult?,
        @SerialName("arrived_at") val arrivedAt: ServerTime?,
        /** A photo of the place by the Korea Tourism Organization, which has to be named with it. Often there is none. */
        @SerialName("photo_url") val photoUrl: String? = null,
    ) : TripStep
}

object TripStepSerializer : JsonContentPolymorphicSerializer<TripStep>(TripStep::class) {
    override fun selectDeserializer(element: JsonElement): DeserializationStrategy<TripStep> =
        when (val status = element.jsonObject["status"]?.jsonPrimitive?.content) {
            "LOCKED" -> TripStep.Locked.serializer()
            "OPEN" -> TripStep.Open.serializer()
            "ARRIVED", "DONE", "SKIPPED" -> TripStep.Revealed.serializer()
            else -> throw SerializationException("Unknown step status: $status")
        }
}

@Serializable
enum class ArriveMethod { BUTTON, GEO }

/** [lat] and [lng] go with [ArriveMethod.GEO] only. Never store or log them. */
@Serializable
data class ArriveRequest(
    val method: ArriveMethod = ArriveMethod.BUTTON,
    val lat: Double? = null,
    val lng: Double? = null,
)

@Serializable
data class ArriveResponse(
    val step: TripStep.Revealed,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("return_alert_at") val returnAlertAt: ServerTime,
    /** See [TripPublic.canChat]. */
    @SerialName("can_chat") val canChat: Boolean = false,
)

@Serializable
enum class MissionType {
    @SerialName("사진") PHOTO,
    @SerialName("찾기") FIND,
    @SerialName("퀴즈") QUIZ,
    @SerialName("구매·체험") BUY_OR_TRY,
    @SerialName("기록") NOTE,
    @SerialName("게임") GAME,
}

@Serializable
enum class MissionResult { PASSED, FAILED, SKIPPED }

@Serializable
enum class MissionAction { ANSWER, DONE, SKIP }

@Serializable
data class Mission(
    @SerialName("mission_id") val missionId: String,
    val type: MissionType,
    val prompt: String,
    val skippable: Boolean,
)

@Serializable
data class MissionRequest(
    @SerialName("mission_id") val missionId: String,
    val action: MissionAction,
    val answer: String? = null,
)

@Serializable
data class MissionResponse(
    val result: MissionResult,
    val stamp: Boolean,
    val explanation: String?,
    val step: TripStep.Revealed,
    @SerialName("next_step") val nextStep: TripStep.Open?,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("return_alert_at") val returnAlertAt: ServerTime,
    /** See [TripPublic.canChat]. */
    @SerialName("can_chat") val canChat: Boolean = false,
)

@Serializable
data class TripSummary(
    @SerialName("share_code") val shareCode: String,
    @SerialName("trip_date") val tripDate: String,
    @SerialName("reveal_mode") val revealMode: RevealMode,
    val region: String,
    val status: TripStatus,
    val stamps: Int,
    val steps: List<SummaryStep>,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("return_alert_at") val returnAlertAt: ServerTime,
) {
    /** Places the traveller really was at; a place passed by has no arrival time. */
    val visited: Int get() = steps.count { it.arrivedAt != null }
}

@Serializable
data class SummaryStep(
    val seq: Int,
    val status: StepStatus,
    val name: String,
    val category: String,
    val tags: List<String>,
    val lat: Double?,
    val lng: Double?,
    @SerialName("alight_stop") val alightStop: String?,
    @SerialName("kakao_place_url") val kakaoPlaceUrl: String?,
    @SerialName("mission_result") val missionResult: MissionResult?,
    @SerialName("arrived_at") val arrivedAt: ServerTime?,
)
