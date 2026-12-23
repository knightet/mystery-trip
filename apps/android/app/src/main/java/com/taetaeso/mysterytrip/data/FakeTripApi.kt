package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.BasePlaces
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.HealthResponse
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.RegionsResponse
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.ReturnRoute
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripChange
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripChatResponse
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlin.time.Duration

/**
 * A server that lives in the app, for screens and tests without a network.
 *
 * Every value it returns comes from packages/contracts/examples; only the progress of the trip
 * (which step is open, how many stamps) is kept here. The examples describe a mission for one step
 * only, so the other steps borrow it.
 *
 * @param generateTime how long making courses pretends to take
 * @param readExample returns the text of an example, given its file name without ".json"
 */
class FakeTripApi(
    private val generateTime: Duration = Duration.ZERO,
    private val readExample: (String) -> String,
) : TripApi {

    override val takesPhotos = true

    private val lock = Mutex()
    private var trip: TripPublic? = null
        set(value) {
            field = value?.run { copy(canChat = status == TripStatus.IN_PROGRESS && steps.any { it.wasReached } && steps.any { it !is TripStep.Revealed }) }
        }

    /** The change waiting for a yes. */
    private var change: TripChange? = null

    override suspend fun getHealth(): HealthResponse = example("health_response")

    override suspend fun listRegions(): RegionsResponse = example("regions_response")

    /** Nothing is known in 서울. */
    override suspend fun findBasePlaces(request: DepartureRouteRequest): BasePlaces =
        example(if (request.query?.contains("서울") == true) "base_places_none" else "base_places")

    override suspend fun generateCourses(request: GenerateRequest): GenerateResponse {
        delay(generateTime)
        return example(
            when (request.revealMode) {
                RevealMode.FULL -> "generate_response_full"
                RevealMode.PARTIAL -> "generate_response_partial"
                RevealMode.RANDOM -> "generate_response_random"
            },
        )
    }

    override suspend fun createTrip(request: TripCreateRequest): TripCreateResponse = lock.withLock {
        val example = example<TripCreateResponse>("trip_create_response")
        val created = example.trip.copy(revealMode = request.revealMode)
        trip = created
        example.copy(trip = created)
    }

    override suspend fun getTrip(code: String): TripPublic = lock.withLock { find(code) }

    /** Anything typed with 서울 in it is too far away. */
    override suspend fun getDepartureRoute(code: String, request: DepartureRouteRequest): DepartureRoute = lock.withLock {
        find(code)
        example(if (request.query?.contains("서울") == true) "departure_route_none" else "departure_route")
    }

    override suspend fun getReturnRoute(code: String, request: DepartureRouteRequest): ReturnRoute = lock.withLock {
        find(code)
        example("return_route")
    }

    /** The examples hold a route to the second step only. */
    override suspend fun getStepRoute(code: String, seq: Int): StepRoute = lock.withLock {
        when (find(code).step(seq)) {
            is TripStep.Locked -> fail("STEP_LOCKED")
            is TripStep.Revealed -> fail("STEP_NOT_OPEN")
            is TripStep.Open -> example<StepRoute>("step_route").takeIf { it.seq == seq }
                ?: example<StepRoute>("step_route_none").copy(seq = seq)
        }
    }

    /** The way of the example, wherever the phone is. */
    override suspend fun getStepRouteFromHere(code: String, seq: Int, request: StepRouteRequest): StepRoute = lock.withLock {
        when (find(code).step(seq)) {
            is TripStep.Locked -> fail("STEP_LOCKED")
            is TripStep.Revealed -> fail("STEP_NOT_OPEN")
            is TripStep.Open -> example<StepRoute>("step_route").copy(seq = seq)
        }
    }

    override suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest): ArriveResponse =
        lock.withLock {
            val now = find(code)
            val arrived = when (val step = now.step(seq)) {
                is TripStep.Locked -> fail("STEP_LOCKED")
                is TripStep.Open -> reveal(step)
                is TripStep.Revealed -> step // pressing twice changes nothing
            }
            trip = now.with(arrived)
            ArriveResponse(arrived, now.leaveLastPlaceBy, now.returnAlertAt, find(code).canChat)
        }

    override suspend fun submitMission(
        code: String,
        seq: Int,
        request: MissionRequest,
        photo: ByteArray?,
    ): MissionResponse = lock.withLock {
        val now = find(code)
        val step = now.step(seq) as? TripStep.Revealed ?: fail("STEP_LOCKED")
        if (step.status != StepStatus.ARRIVED) fail("STEP_ALREADY_DONE")
        if (step.missions.none { it.missionId == request.missionId }) fail("MISSION_NOT_FOUND")

        val skipped = request.action == MissionAction.SKIP
        val answer = example<MissionResponse>(if (skipped) "mission_response_skip" else "mission_response")
        val finished = step.copy(
            status = if (skipped) StepStatus.SKIPPED else StepStatus.DONE,
            missionResult = if (skipped) MissionResult.SKIPPED else MissionResult.PASSED,
        )
        val moved = now
            .copy(stamps = now.stamps + if (answer.stamp) 1 else 0)
            .with(finished)
            .openAfter(seq)
        trip = moved
        answer.copy(step = finished, nextStep = moved.steps.find { it.seq == seq + 1 } as? TripStep.Open, canChat = find(code).canChat)
    }

    override suspend fun advanceTrip(code: String): TripPublic = lock.withLock {
        val now = find(code)
        val finished = when (val step = now.step(now.currentSeq)) {
            is TripStep.Locked -> fail("STEP_LOCKED")
            // Moved on without arriving, so there is no arrival time.
            is TripStep.Open -> reveal(step).copy(status = StepStatus.SKIPPED, arrivedAt = null)
            is TripStep.Revealed ->
                if (step.status == StepStatus.ARRIVED) step.copy(status = StepStatus.SKIPPED) else step
        }
        trip = now.with(finished).openAfter(finished.seq)
        find(code)
    }

    /** Whoever only wants to change something is asked what. Everything else gets another secret place next. */
    override suspend fun chatTrip(code: String, request: TripChatRequest): TripChatResponse = lock.withLock {
        val now = find(code)
        if (!now.canChat) fail("CHAT_NOT_READY")
        if (request.message.endsWith("싶어")) return@withLock example("trip_chat_response_ask")
        val answer = example<TripChatResponse>("trip_chat_response_proposal")
        val next = now.steps.first { it !is TripStep.Revealed }.seq
        answer.copy(proposal = answer.proposal?.copy(seq = next)).also { change = it.proposal }
    }

    /** The examples have no other places, so only the times change. */
    override suspend fun applyTripChange(code: String, changeId: String): TripPublic = lock.withLock {
        val now = find(code)
        val made = change?.takeIf { it.changeId == changeId } ?: fail("CHANGE_GONE")
        change = null
        trip = now.copy(leaveLastPlaceBy = made.leaveLastPlaceBy, returnAlertAt = made.leaveLastPlaceBy.minusMinutes(30))
        find(code)
    }

    override suspend fun getTripSummary(code: String): TripSummary = lock.withLock {
        val now = find(code)
        if (now.status != TripStatus.FINISHED) fail("SUMMARY_NOT_READY")
        val example = example<TripSummary>("trip_summary")
        example.copy(
            revealMode = now.revealMode,
            stamps = now.stamps,
            steps = example.steps.map { place ->
                val step = now.step(place.seq) as TripStep.Revealed
                place.copy(
                    status = step.status,
                    missionResult = step.missionResult,
                    arrivedAt = step.arrivedAt,
                )
            },
        )
    }

    private fun find(code: String): TripPublic =
        trip?.takeIf { it.shareCode == code } ?: fail("TRIP_NOT_FOUND")

    private val TripStep.wasReached: Boolean get() = this is TripStep.Revealed && arrivedAt != null

    private fun TripPublic.step(seq: Int): TripStep =
        steps.find { it.seq == seq } ?: fail("STEP_NOT_FOUND")

    private fun TripPublic.with(step: TripStep): TripPublic =
        copy(steps = steps.map { if (it.seq == step.seq) step else it })

    private fun TripPublic.openAfter(seq: Int): TripPublic {
        val next = steps.find { it.seq == seq + 1 } ?: return copy(status = TripStatus.FINISHED)
        if (next !is TripStep.Locked) return this
        return with(open(next.seq)).copy(currentSeq = next.seq)
    }

    private fun open(seq: Int): TripStep.Open {
        val place = placeOf(seq)
        val next = example<MissionResponse>("mission_response").nextStep?.takeIf { it.seq == seq }
        val planned = next?.plannedArriveAt
            ?: example<ArriveResponse>("arrive_response").step.takeIf { it.seq == seq }?.plannedArriveAt
            ?: place.arrivedAt
            ?: fail("STEP_NOT_FOUND")
        return TripStep.Open(
            seq,
            tags = place.tags,
            plannedArriveAt = planned,
            lat = place.lat,
            lng = place.lng,
            busNumbers = next?.busNumbers.orEmpty(),
        )
    }

    private fun reveal(step: TripStep.Open): TripStep.Revealed {
        val place = placeOf(step.seq)
        return TripStep.Revealed(
            seq = step.seq,
            status = StepStatus.ARRIVED,
            tags = step.tags,
            plannedArriveAt = step.plannedArriveAt,
            name = place.name,
            lat = place.lat,
            lng = place.lng,
            alightStop = place.alightStop,
            kakaoPlaceUrl = place.kakaoPlaceUrl,
            missions = example<ArriveResponse>("arrive_response").step.missions,
            missionResult = null,
            arrivedAt = place.arrivedAt,
        )
    }

    private fun placeOf(seq: Int) =
        example<TripSummary>("trip_summary").steps.find { it.seq == seq } ?: fail("STEP_NOT_FOUND")

    private inline fun <reified T> example(name: String): T = ContractJson.decodeFromString(readExample(name))

    private fun fail(code: String): Nothing = throw ApiException(ApiError(code, messageKo = code, messageEn = code))
}
