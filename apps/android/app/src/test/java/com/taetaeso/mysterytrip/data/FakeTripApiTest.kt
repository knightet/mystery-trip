package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class FakeTripApiTest {

    private val api = FakeTripApi(readExample = Contracts::example)

    private suspend fun start(mode: RevealMode = RevealMode.PARTIAL): String =
        api.createTrip(TripCreateRequest("any", planIndex = 0, revealMode = mode)).shareCode

    private suspend fun finishStep(code: String, seq: Int, action: MissionAction) =
        api.submitMission(code, seq, MissionRequest(api.arriveStep(code, seq).step.missions.first().missionId, action))

    private suspend fun assertFails(code: String, call: suspend () -> Unit) {
        try {
            call()
        } catch (e: ApiException) {
            assertEquals(code, e.error.code)
            return
        }
        fail("expected $code")
    }

    @Test
    fun `a trip runs from the first step to the summary`() = runTest {
        val code = start()

        finishStep(code, 1, MissionAction.SKIP)
        finishStep(code, 2, MissionAction.DONE)
        val last = finishStep(code, 3, MissionAction.DONE)

        assertNull(last.nextStep)
        assertEquals(TripStatus.FINISHED, api.getTrip(code).status)
        val summary = api.getTripSummary(code)
        assertEquals(2, summary.stamps)
        assertEquals(listOf(MissionResult.SKIPPED, MissionResult.PASSED, MissionResult.PASSED), summary.steps.map { it.missionResult })
    }

    @Test
    fun `no later place is named before arriving`() = runTest {
        val code = start(RevealMode.RANDOM)
        finishStep(code, 1, MissionAction.DONE)

        val trip = api.getTrip(code)
        assertTrue(trip.steps[1] is TripStep.Open)
        assertTrue(trip.steps[2] is TripStep.Locked)
        val sent = ContractJson.encodeToString(trip)
        assertFalse("성심당" in sent)
        assertFalse("중앙시장" in sent)
    }

    @Test
    fun `moving on without arriving opens the next step and leaves no arrival time`() = runTest {
        val code = start()

        val trip = api.advanceTrip(code)

        val skipped = trip.steps[0] as TripStep.Revealed
        assertEquals(StepStatus.SKIPPED, skipped.status)
        assertNull(skipped.arrivedAt)
        assertEquals(2, trip.currentSeq)
        assertEquals(0, trip.stamps)
    }

    @Test
    fun `sending the same mission twice gives one stamp`() = runTest {
        val code = start()
        finishStep(code, 1, MissionAction.DONE)
        assertFails("STEP_ALREADY_DONE") { finishStep(code, 1, MissionAction.DONE) }

        val trip = api.getTrip(code)
        assertEquals(1, trip.stamps)
        assertEquals(2, trip.currentSeq)
    }

    @Test
    fun `requests out of order are refused like on the server`() = runTest {
        assertFails("TRIP_NOT_FOUND") { api.getTrip("NOTATRIP") }
        val code = start()
        assertFails("STEP_LOCKED") { api.arriveStep(code, 2) }
        assertFails("STEP_NOT_FOUND") { api.arriveStep(code, 9) }
        assertFails("SUMMARY_NOT_READY") { api.getTripSummary(code) }
        api.arriveStep(code, 1)
        assertFails("MISSION_NOT_FOUND") { api.submitMission(code, 1, MissionRequest("other", MissionAction.DONE)) }
    }
}
