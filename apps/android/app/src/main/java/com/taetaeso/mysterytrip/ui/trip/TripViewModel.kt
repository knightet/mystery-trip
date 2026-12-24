package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Base
import com.taetaeso.mysterytrip.data.BaseMemory
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.WayMemory
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.ArriveMethod
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.Mission
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.ui.guide.Goal
import com.taetaeso.mysterytrip.ui.guide.Guide
import com.taetaeso.mysterytrip.ui.guide.Track
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import kotlinx.coroutines.launch

/** The trip while it is going on: either on the way to a secret place, or at [place]. */
class TripViewModel(
    private val api: TripApi,
    private val diary: TripDiary,
    private val alert: ReturnAlert,
    private val arrivalRadius: Int,
    val code: String,
    private val ways: WayMemory = WayMemory(),
    private val bases: BaseMemory = BaseMemory(),
) : ViewModel() {

    enum class Work { NONE, LOADING, MOVING_ON, SENDING }

    /** What came of the last mission sent. */
    data class Verdict(val missionId: String, val result: MissionResult, val explanation: String?)

    var trip by mutableStateOf<TripPublic?>(null)
        private set

    /** The place the traveller is at. Null on the way to the next one. */
    var place by mutableStateOf<TripStep.Revealed?>(null)
        private set

    /** True right after arriving, until the seal has been seen to open. */
    var sealed by mutableStateOf(false)
        private set
    var verdict by mutableStateOf<Verdict?>(null)
        private set
    var photoUnreadable by mutableStateOf(false)
        private set

    /** The mission sent last, so that what came of it is said on its own card. Null once anything else is asked. */
    var sent by mutableStateOf<String?>(null)
        private set
    var work by mutableStateOf(Work.NONE)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set

    /** The way to each step it is known for, by order. */
    val routes: Map<Int, StepRoute> get() = ways[code]
    private var askedFor: Int? = null

    /** How often the plan has changed. A way asked for before the last change leads to a place that may be gone. */
    private var changes = 0

    /** Where the phone was last seen, for the map. Only here, and only while the trip is on the screen. */
    var here by mutableStateOf<Position?>(null)
        private set

    /** The last answer to "from where I am", for whichever step was open then. */
    private var askedFromHere by mutableStateOf<StepRoute?>(null)
    var wayFailure by mutableStateOf<Failure?>(null)
        private set
    var findingWay by mutableStateOf(false)
        private set

    /** The way from where the traveller was when they asked, or why there is none. Null until they ask at this step. */
    val wayFromHere: StepRoute? get() = askedFromHere?.takeIf { it.seq == trip?.heading?.seq }

    /** The way to follow now: from where the traveller asked, or else from the last place. */
    val wayAhead: StepRoute? get() = wayFromHere?.takeIf { it.available } ?: trip?.heading?.let { routes[it.seq] }

    /** Where the trip starts, as chosen before it was made or on this screen. Null once the app has been closed. */
    val start: Base? get() = bases.start(code)
    private var askedFromStart = false

    /** Why there is no way to lead along to the first ride from where the phone is. */
    var guideRefused by mutableStateOf<DepartureRoute?>(null)
        private set

    /** The way from [start]. It is kept only while the screen is open. */
    var departure by mutableStateOf<DepartureRoute?>(null)
        private set
    var departureFailure by mutableStateOf<Failure?>(null)
        private set
    var findingDeparture by mutableStateOf(false)
        private set

    /** Set once the traveller asks to be led there. */
    private var leading by mutableStateOf<Guide?>(null)

    /** The guide along the way, while the step it was for is still the open one. */
    val guide: Guide? get() = leading?.takeIf { place == null && it.seq == trip?.heading?.seq }

    /** Where the traveller has been led to so far, by goal and step. Only while the screen is open. */
    private var guided by mutableStateOf(emptySet<Pair<Goal, Int>>())

    /** The traveller was led to [goal] of the open step before, so the button offers to start again. */
    fun guidedBefore(goal: Goal): Boolean = trip?.heading?.let { (goal to it.seq) in guided } == true

    /** The step last seen to be within reach, and the one the traveller was seen to be on the way to. */
    private var reached by mutableStateOf<Int?>(null)
    private var approaching: Int? = null

    val takesPhotos: Boolean get() = api.takesPhotos

    /** What the traveller wrote at each place, by order. Kept on the phone only. */
    val notes: Map<Int, String> get() = diary.notes(code)

    /** The place is close by, but it is up to the traveller to open it. */
    val nearby: Boolean get() = reached != null && reached == trip?.heading?.seq

    /** The phone was last seen too far from the open step to be there. False when nobody knows. */
    val farAway: Boolean get() {
        val heading = trip?.heading ?: return false
        val seen = here ?: return false
        return seen.distanceTo(heading.lat ?: return false, heading.lng ?: return false) > arrivalRadius + seen.accuracy
    }

    /** How far each step was, in metres, when the traveller was first seen on the way to it. Gone with the screen. */
    private var setOff by mutableStateOf(emptyMap<Int, Double>())

    /**
     * How much of the way to the open step lies behind, as the crow flies, for the step bar. It counts from where
     * the traveller was first seen on the way, or from the last place if that is farther. Null without a position
     * or without the spot of the step.
     */
    val wayGone: Float? get() {
        val heading = trip?.heading ?: return null
        val lat = heading.lat ?: return null
        val lng = heading.lng ?: return null
        val left = here?.distanceTo(lat, lng) ?: return null
        return wayGone(from = setOff[heading.seq] ?: startOf(lat, lng, left), left)
    }

    /** The larger of [left] and how far the step at [lat], [lng] is from the last place. */
    private fun startOf(lat: Double, lng: Double, left: Double): Double {
        val last = trip?.behind?.lastOrNull()
        val lastLat = last?.lat
        val lastLng = last?.lng
        val fromLast = if (lastLat != null && lastLng != null) Position(lastLat, lastLng, 0f).distanceTo(lat, lng) else 0.0
        return maxOf(left, fromLast)
    }

    init {
        load()
    }

    fun load() = working(Work.LOADING) { catchUp() }

    private suspend fun catchUp() = show(api.getTrip(code))

    private fun show(now: TripPublic) {
        trip = now
        place = now.steps.filterIsInstance<TripStep.Revealed>()
            .find { it.seq == now.currentSeq && it.status == StepStatus.ARRIVED }
    }

    /**
     * The plan ahead has changed to [now]. What was known about the steps ahead was about other places: their ways,
     * how far off they were, and whether the traveller has got close.
     */
    fun changed(now: TripPublic) {
        forgetAhead(now)
        show(now)
        alert.watch(now)
        findRoute()
    }

    /** The plan may have changed without this phone hearing of it. */
    fun lookAgain() = working(Work.LOADING) {
        val now = api.getTrip(code)
        forgetAhead(now)
        show(now)
    }

    private fun forgetAhead(now: TripPublic) {
        val from = now.behindOrHere + 1
        changes++
        ways.forgetFrom(code, from)
        setOff = setOff.filterKeys { it < from }
        guided = guided.filterTo(mutableSetOf()) { it.second < from }
        askedFor = null
        askedFromHere = null
        wayFailure = null
        approaching = null
        reached = null
        stopGuide()
    }

    fun arrive() {
        val heading = trip?.heading ?: return
        working(Work.MOVING_ON) { open(heading.seq, ArriveRequest()) }
    }

    /**
     * Opens the place when the traveller has come from outside its radius. Whoever was inside all along, as with
     * two places next to each other, gets to see the tags first and presses the button.
     */
    fun moved(here: Position) {
        this.here = here
        trip?.heading?.let { heading ->
            val lat = heading.lat
            val lng = heading.lng
            if (lat != null && lng != null && heading.seq !in setOff) {
                setOff = setOff + (heading.seq to startOf(lat, lng, here.distanceTo(lat, lng)))
            }
        }
        followGuide(here)
        val heading = trip?.heading ?: return
        if (place != null || work != Work.NONE || here.accuracy > arrivalRadius) return
        val distance = here.distanceTo(heading.lat ?: return, heading.lng ?: return)
        reached = heading.seq.takeIf { distance <= arrivalRadius }
        if (reached == null) {
            if (distance > arrivalRadius + here.accuracy) approaching = heading.seq
            return
        }
        if (approaching != heading.seq) return
        approaching = null
        // Nobody asked for this, so nobody is told when it fails. The button is still there.
        working(Work.MOVING_ON) { attempt { open(heading.seq, ArriveRequest(ArriveMethod.GEO, here.lat, here.lng)) } }
    }

    private suspend fun open(seq: Int, request: ArriveRequest) {
        val answer = api.arriveStep(code, seq, request)
        trip = trip?.with(answer.step)?.copy(
            leaveLastPlaceBy = answer.leaveLastPlaceBy,
            returnAlertAt = answer.returnAlertAt,
            canChat = answer.canChat,
        )
        verdict = null
        place = answer.step
        sealed = true
    }

    fun sealOpened() {
        sealed = false
    }

    /** Ends the step as it is and opens the next one, without a stamp. */
    fun skipStep() {
        val mission = place?.missions?.firstOrNull { it.skippable }
        working(Work.MOVING_ON) {
            if (mission != null) {
                take(api.submitMission(code, checkNotNull(place).seq, MissionRequest(mission.missionId, MissionAction.SKIP)))
            } else {
                trip = api.advanceTrip(code)
            }
            place = null
        }
    }

    /** Leaves a place that is finished. */
    fun goOn() {
        if (place?.status != StepStatus.ARRIVED) place = null
    }

    /** Nobody checks these. The traveller says so. */
    fun done(mission: Mission) = send(mission, MissionAction.DONE)

    fun answer(mission: Mission, text: String) = send(mission, MissionAction.ANSWER, answer = text)

    /** The words stay on this phone. The server only learns that the mission is done. */
    fun write(mission: Mission, text: String) {
        val seq = place?.seq ?: return
        send(mission, MissionAction.DONE) { diary.note(code, seq, text) }
    }

    /** @param read gives the picture as JPEG, or null when it cannot be opened */
    fun sendPhoto(mission: Mission, read: suspend () -> ByteArray?) =
        send(mission, MissionAction.DONE, read = read)

    private fun send(
        mission: Mission,
        action: MissionAction,
        answer: String? = null,
        read: (suspend () -> ByteArray?)? = null,
        onPassed: suspend () -> Unit = {},
    ) {
        val seq = place?.seq ?: return
        working(Work.SENDING) {
            sent = mission.missionId
            verdict = null
            val photo = read?.invoke()
            if (read != null && photo == null) {
                photoUnreadable = true
                return@working
            }
            val response = api.submitMission(code, seq, MissionRequest(mission.missionId, action, answer), photo)
            take(response)
            verdict = Verdict(mission.missionId, response.result, response.explanation)
            if (response.result == MissionResult.PASSED) onPassed()
        }
    }

    private fun take(answer: MissionResponse) {
        val now = trip ?: return
        val over = answer.step.status != StepStatus.ARRIVED
        val moved = answer.nextStep?.let { now.with(answer.step).with(it).copy(currentSeq = it.seq) } ?: now.with(answer.step)
        trip = moved.copy(
            stamps = now.stamps + if (answer.stamp) 1 else 0,
            status = if (over && answer.step.seq == now.steps.maxOf { it.seq }) TripStatus.FINISHED else now.status,
            leaveLastPlaceBy = answer.leaveLastPlaceBy,
            returnAlertAt = answer.returnAlertAt,
            canChat = answer.canChat,
        )
        place = answer.step
    }

    /** Finds the way from [from] and leads along it. When there is none, the card that was pressed says why. */
    fun startGuide(goal: Goal, from: Position) {
        here = from
        if (goal == Goal.PLACE) findWayFromHere(from, guided = true)
        else findDeparture(DepartureRouteRequest.here(from.lat, from.lng), guidedFrom = from)
    }

    fun stopGuide() {
        leading = null
    }

    private fun followGuide(here: Position) {
        val now = guide?.moved(here) ?: return
        leading = now
        if (!now.isLost || findingWay || findingDeparture) return
        leading = now.retry(here)
        startGuide(now.goal, here)
    }

    /** Another place to start from, in the region the trip starts in. */
    fun startFrom(base: Base) {
        bases.keep(code, start = base)
        departure = null
        findFromStart()
    }

    fun findFromStart() {
        start?.request?.let { findDeparture(it) }
    }

    /**
     * Asks the way from [from] to the first ride. Neither is written anywhere.
     *
     * @param guidedFrom where the phone is, to lead along the answer from there. [departure] stays as it is
     */
    fun findDeparture(from: DepartureRouteRequest, guidedFrom: Position? = null) {
        if (findingDeparture) return
        val seq = trip?.heading?.seq
        val again = guide != null
        findingDeparture = true
        departureFailure = null
        guideRefused = null
        viewModelScope.launch {
            departureFailure = attempt {
                val answer = api.getDepartureRoute(code, from)
                if (guidedFrom == null) departure = answer
                else if (!answer.available) guideRefused = answer
                else if (seq != null) lead(Goal.TERMINAL, seq, Track(answer.legs), guidedFrom, again)
            }
            findingDeparture = false
        }
    }

    /** Asks the way from [from] to the open step. Asking again starts from the new position. */
    fun findWayFromHere(from: Position, guided: Boolean = false) {
        val seq = trip?.heading?.seq ?: return
        if (findingWay) return
        val again = guide != null
        here = from
        findingWay = true
        wayFailure = null
        val asked = changes
        viewModelScope.launch {
            wayFailure = attempt {
                val answer = api.getStepRouteFromHere(code, seq, StepRouteRequest(from.lat, from.lng))
                if (asked != changes) return@attempt
                askedFromHere = answer
                if (guided && answer.available) lead(Goal.PLACE, seq, Track(answer.legs, streets = !answer.isEstimate), from, again)
            }
            findingWay = false
        }
    }

    /** @param again it is another way for a guide that was on. If the traveller has ended it by now, it stays off */
    private fun lead(goal: Goal, seq: Int, track: Track, from: Position, again: Boolean) {
        if (again && guide == null || track.length == 0.0) return
        leading = Guide(goal, seq, track, askedAt = from, retries = if (again) guide?.retries ?: 0 else 0)
        guided = guided + (goal to seq)
        here?.let { leading = leading?.moved(it) }
    }

    private fun working(kind: Work, ask: suspend () -> Unit) {
        if (work != Work.NONE) return
        work = kind
        failure = null
        photoUnreadable = false
        sent = null
        viewModelScope.launch {
            failure = attempt(ask)
            if (failure?.behind == true) failure = attempt { catchUp() }
            trip?.let(alert::watch)
            work = Work.NONE
            findRoute()
        }
    }

    /**
     * Asks once for each step. The route begins at the last place visited. Without an answer the map shows the direction.
     */
    private fun findRoute() {
        val now = trip ?: return
        val seq = now.heading?.seq ?: return
        if (now.finishedSteps == 0 && !askedFromStart) {
            askedFromStart = true
            findFromStart()
        }
        if (seq == askedFor) return
        askedFor = seq
        val asked = changes
        viewModelScope.launch {
            val failed = attempt {
                val route = api.getStepRoute(code, seq)
                if (route.available && asked == changes) ways.add(code, seq, route)
            }
            // Try again the next time something is asked of the server.
            if (failed?.offline == true) askedFor = null
        }
    }
}

/**
 * The part of a way that lies behind, from [from] metres away to [left] metres away. It stops at [MOST_GONE]:
 * only arriving fills it.
 */
internal fun wayGone(from: Double, left: Double): Float =
    if (from <= 0.0) MOST_GONE else (1 - left / from).coerceIn(0.0, MOST_GONE.toDouble()).toFloat()

/** As full as the bar gets before the traveller is there. */
internal const val MOST_GONE = 0.9f

/** The secret place the traveller is heading to. */
val TripPublic.heading: TripStep.Open?
    get() = steps.filterIsInstance<TripStep.Open>().firstOrNull()

/** The places that can be looked back at, first one first. Never one still ahead. */
val TripPublic.behind: List<TripStep.Revealed>
    get() = steps.filterIsInstance<TripStep.Revealed>().filter { it.seq < (heading?.seq ?: Int.MAX_VALUE) }

/** The last step the traveller has got to or passed by. 0 before the first. */
private val TripPublic.behindOrHere: Int
    get() = steps.filterIsInstance<TripStep.Revealed>().maxOfOrNull { it.seq } ?: 0

/** How many stops are behind the traveller, visited or not. */
val TripPublic.finishedSteps: Int
    get() = steps.count { it.status == StepStatus.DONE || it.status == StepStatus.SKIPPED }

/** How many days until the trip begins. 0 from its day on, and once the traveller has been to a place. */
fun TripPublic.daysUntil(today: LocalDate): Int =
    if (finishedSteps > 0 || steps.any { it is TripStep.Revealed }) 0
    else ChronoUnit.DAYS.between(today, LocalDate.parse(tripDate)).toInt().coerceAtLeast(0)

/** How many places are still secret. */
val TripPublic.secretsLeft: Int
    get() = steps.count { it !is TripStep.Revealed }

private fun TripPublic.with(step: TripStep) = copy(steps = steps.map { if (it.seq == step.seq) step else it })
