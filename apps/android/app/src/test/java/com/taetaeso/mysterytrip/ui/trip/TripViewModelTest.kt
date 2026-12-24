package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import java.time.LocalDate
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.WayMemory
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.ui.guide.Goal
import com.taetaeso.mysterytrip.ui.returning.ReturnViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException

@OptIn(ExperimentalCoroutinesApi::class)
class TripViewModelTest {

    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        var online = true
        var strict = false
        var wrong = false
        var losesAnswer = false
        var alertAt: ServerTime? = null
        val sent = mutableListOf<MissionRequest>()
        var photo: ByteArray? = null
        val routesAsked = mutableListOf<Int>()

        override suspend fun getStepRoute(code: String, seq: Int): StepRoute {
            routesAsked += seq
            if (!online) throw IOException()
            return fake.getStepRoute(code, seq)
        }

        override suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest): ArriveResponse {
            if (!online) throw IOException()
            val answer = fake.arriveStep(code, seq, request)
            return answer.copy(returnAlertAt = alertAt ?: answer.returnAlertAt)
        }

        override suspend fun submitMission(code: String, seq: Int, request: MissionRequest, photo: ByteArray?): MissionResponse {
            if (!online) throw IOException()
            sent += request
            this.photo = photo
            if (!strict) {
                val answer = fake.submitMission(code, seq, request, photo)
                if (losesAnswer) throw IOException()
                return if (wrong) answer.copy(result = MissionResult.FAILED, stamp = false, explanation = "정답: 1956") else answer
            }
            // Not good enough: the step stays as it was.
            val step = fake.arriveStep(code, seq).step
            val trip = fake.getTrip(code)
            return MissionResponse(MissionResult.FAILED, false, null, step, null, trip.leaveLastPlaceBy, trip.returnAlertAt)
        }
    }

    private class Alert : ReturnAlert {
        var at: ServerTime? = null
        override fun watch(trip: TripPublic) { at = trip.returnAlertAt }
        override fun forget(code: String) { at = null }
    }

    private val server = Server()
    private val alert = Alert()
    private val diary = TripDiary(MemoryStore(TripDiary.Page()))
    private val card = ContractJson.decodeFromString<GenerateResponse>(Contracts.example("generate_response_partial")).cards.first()

    private suspend fun depart(): TripViewModel {
        val code = server.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)).shareCode
        diary.begin(code, card, TripWish(date = LocalDate.of(2026, 12, 28)), stops = 3)
        return TripViewModel(server, diary, alert, 100, code)
    }

    private fun TripViewModel.mission() = place!!.missions.first()

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `only the places behind can be looked back at`() = runTest {
        val model = depart()
        assertEquals(emptyList<Int>(), model.trip!!.behind.map { it.seq })

        model.arrive()
        model.sealOpened()
        model.skipStep()
        assertEquals(listOf(1), model.trip!!.behind.map { it.seq })
        assertEquals(2, model.trip!!.heading!!.seq)

        model.skipStep()
        assertEquals(listOf(1, 2), model.trip!!.behind.map { it.seq })
    }

    @Test
    fun `from the first tags to the end of the trip`() = runTest {
        val model = depart()
        repeat(3) { index ->
            assertEquals(index + 1, model.trip!!.heading!!.seq)
            model.arrive()
            assertTrue(model.sealed)
            model.sealOpened()
            model.sendPhoto(model.mission()) { byteArrayOf(1) }
            assertEquals(MissionResult.PASSED, model.verdict!!.result)
            model.goOn()
        }
        assertEquals(3, model.trip!!.stamps)
        assertEquals(TripStatus.FINISHED, model.trip!!.status)
        assertNull(model.place)
    }

    @Test
    fun `what the app keeps is what the server says`() = runTest {
        val model = depart()
        model.arrive()
        model.sendPhoto(model.mission()) { byteArrayOf(1) }
        model.goOn()
        model.skipStep()
        assertEquals(server.getTrip(model.code), model.trip)
        model.arrive()
        model.skipStep()
        assertEquals(server.getTrip(model.code), model.trip)
    }

    @Test
    fun `the route to each step is asked for once`() = runTest {
        val model = depart()
        assertTrue("the first step has none", model.routes.isEmpty())
        model.arrive()
        model.done(model.mission())
        model.goOn()
        assertEquals(setOf(2), model.routes.keys)
        model.arrive()
        model.done(model.mission())
        assertEquals(listOf(1, 2, 3), server.routesAsked)
    }

    @Test
    fun `the ways outlast the screen, for this trip only`() = runTest {
        val ways = WayMemory()
        val code = depart().code
        val model = TripViewModel(server, diary, alert, 100, code, ways)
        model.arrive()
        model.skipStep()
        assertEquals(setOf(2), ways[code].keys)
        assertEquals("back from the home screen", model.routes, TripViewModel(server, diary, alert, 100, code, ways).routes)

        ways.forget("another")
        assertEquals(setOf(2), ways[code].keys)
        assertTrue(ways["another"].isEmpty())
        ways.add("another", 1, ways[code].getValue(2))
        assertTrue("a new trip takes the place of the old one", ways[code].isEmpty())
        ways.forget("another")
        assertTrue(ways["another"].isEmpty())
    }

    @Test
    fun `whoever passed a place by is led to the next one too`() = runTest {
        val model = depart()
        model.skipStep()
        assertEquals(2, model.trip!!.heading!!.seq)
        assertEquals(listOf(1, 2), server.routesAsked)
    }

    @Test
    fun `a route that cannot be asked for stops nothing and is asked for again`() = runTest {
        server.online = false
        val model = depart()
        assertNull(model.failure)
        server.online = true
        model.load()
        model.load()
        assertEquals(listOf(1, 1), server.routesAsked)
    }

    @Test
    fun `skipping a mission opens the next step without a stamp`() = runTest {
        val model = depart()
        model.arrive()
        model.skipStep()

        assertEquals(MissionAction.SKIP, server.sent.single().action)
        assertNull(model.place)
        assertEquals(2, model.trip!!.heading!!.seq)
        assertEquals(0, model.trip!!.stamps)
    }

    @Test
    fun `a photo that does not pass can be sent again`() = runTest {
        val model = depart()
        model.arrive()
        server.strict = true
        model.sendPhoto(model.mission()) { byteArrayOf(1) }
        assertEquals(MissionResult.FAILED, model.verdict!!.result)
        assertEquals(StepStatus.ARRIVED, model.place!!.status)
        model.goOn()
        assertNotNull("still at the place", model.place)

        server.strict = false
        model.sendPhoto(model.mission()) { byteArrayOf(2) }
        assertEquals(MissionResult.PASSED, model.verdict!!.result)
        assertArrayEquals(byteArrayOf(2), server.photo)
    }

    @Test
    fun `a photo that cannot be opened is not sent`() = runTest {
        val model = depart()
        model.arrive()
        model.sendPhoto(model.mission()) { null }
        assertTrue(model.photoUnreadable)
        assertEquals("said on the card of this mission", model.mission().missionId, model.sent)
        assertTrue(server.sent.isEmpty())
    }

    @Test
    fun `what goes wrong with a mission belongs to it, and the rest to none`() = runTest {
        val model = depart()
        model.arrive()
        val mission = model.mission()
        server.online = false
        model.sendPhoto(mission) { byteArrayOf(1) }
        assertNotNull(model.failure)
        assertEquals(mission.missionId, model.sent)

        model.skipStep()
        assertNotNull(model.failure)
        assertNull("moving on is not about a mission", model.sent)
    }

    @Test
    fun `a wrong answer ends the step without a stamp`() = runTest {
        val model = depart()
        model.arrive()
        server.wrong = true
        model.answer(model.mission(), "1957")
        assertEquals("정답: 1956", model.verdict!!.explanation)
        assertEquals(StepStatus.DONE, model.place!!.status)
        assertEquals(0, model.trip!!.stamps)
        model.goOn()
        assertEquals(2, model.trip!!.heading!!.seq)
    }

    @Test
    fun `saying it is done sends no picture`() = runTest {
        val model = depart()
        model.arrive()
        model.done(model.mission())
        assertEquals(MissionAction.DONE, server.sent.single().action)
        assertNull(server.photo)
        assertEquals(MissionResult.PASSED, model.verdict!!.result)
    }

    @Test
    fun `when the answer got lost, trying again catches up with the server`() = runTest {
        val model = depart()
        model.arrive()
        server.losesAnswer = true
        model.done(model.mission())
        assertTrue(model.failure!!.offline)
        assertEquals(StepStatus.ARRIVED, model.place!!.status)

        model.skipStep()
        assertNull(model.failure)
        assertNull(model.place)
        assertEquals(server.getTrip(model.code), model.trip)
        assertEquals(2, model.trip!!.heading!!.seq)
        assertEquals(1, model.trip!!.stamps)
    }

    @Test
    fun `written lines stay on the phone, quiz answers go out`() = runTest {
        val model = depart()
        model.arrive()
        model.write(model.mission(), "바람이 좋았다")
        assertNull(server.sent.single().answer)
        assertEquals(mapOf(1 to "바람이 좋았다"), diary.notes(model.code))

        model.goOn()
        model.arrive()
        model.answer(model.mission(), "1956")
        assertEquals("1956", server.sent.last().answer)
        assertEquals(MissionAction.ANSWER, server.sent.last().action)
    }

    @Test
    fun `the lines of one trip do not show up in another`() = runTest {
        val model = depart()
        diary.begin("OTHER000", card, TripWish(date = LocalDate.of(2026, 12, 29)), stops = 3)
        diary.note("OTHER000", 1, "다른 여행")

        model.arrive()
        assertTrue(model.notes.isEmpty())
        model.write(model.mission(), "바람이 좋았다")

        assertEquals(mapOf(1 to "바람이 좋았다"), model.notes)
        assertEquals(mapOf(1 to "다른 여행"), diary.notes("OTHER000"))
    }

    @Test
    fun `without a network nothing moves and it can be tried again`() = runTest {
        val model = depart()
        server.online = false
        model.arrive()
        assertNotNull(model.failure)
        assertNull(model.place)

        server.online = true
        model.arrive()
        assertNull(model.failure)
        assertNotNull(model.place)
    }

    @Test
    fun `opening the app again comes back to the same place`() = runTest {
        val model = depart()
        model.arrive()
        val again = TripViewModel(server, diary, alert, 100, model.code)
        assertEquals(model.place, again.place)
        assertFalse("the seal opens only once", again.sealed)
    }

    @Test
    fun `finishing early passes by what is left`() = runTest {
        val model = depart()
        model.arrive()
        val home = ReturnViewModel(server, alert, model.code)
        assertEquals(1, home.trip!!.currentSeq)
        assertEquals("the place reached is no secret any more", 2, home.trip!!.secretsLeft)
        home.finish()

        assertTrue(home.over)
        val trip: TripPublic = server.getTrip(model.code)
        assertEquals(TripStatus.FINISHED, trip.status)
        assertEquals(1, server.getTripSummary(model.code).steps.count { it.arrivedAt != null })
    }

    @Test
    fun `the alert follows the time the server gives, until the trip is over`() = runTest {
        val model = depart()
        assertEquals(model.trip!!.returnAlertAt, alert.at)

        val earlier = model.trip!!.returnAlertAt.minusMinutes(20)
        server.alertAt = earlier
        model.arrive()
        assertEquals(earlier, alert.at)

        val home = ReturnViewModel(server, alert, model.code)
        assertEquals("still on the way", earlier, alert.at)
        home.finish()
        assertNull(alert.at)
    }

    @Test
    fun `the plan can be talked about once the first place is reached`() = runTest {
        val model = depart()
        assertFalse(model.trip!!.canChat)
        model.arrive()
        assertTrue(model.trip!!.canChat)
        assertEquals(server.getTrip(model.code), model.trip)
        model.skipStep()
        assertTrue(model.trip!!.canChat)
        model.skipStep()
        model.arrive()
        assertFalse("nothing is left to change", model.trip!!.canChat)
    }

    @Test
    fun `a changed plan forgets the ways ahead and keeps those behind`() = runTest {
        val ways = WayMemory()
        val code = depart().code
        val model = TripViewModel(server, diary, alert, 100, code, ways)
        model.arrive()
        model.skipStep()
        val old = model.routes.getValue(2)
        ways.add(code, 1, old)
        // The example has no positions.
        val spot = Position(36.33, 127.43, 5f)
        model.changed(model.trip!!.run {
            copy(steps = steps.map { if (it is TripStep.Open) it.copy(lat = spot.lat, lng = spot.lng) else it })
        })
        model.startGuide(Goal.PLACE, spot)
        model.moved(spot)
        assertTrue(model.nearby && model.guide != null && model.wayFromHere != null)
        server.routesAsked.clear()

        // Another place at the same step, somewhat later.
        val by = model.trip!!.returnAlertAt.minusMinutes(15)
        val now = model.trip!!.run {
            copy(steps = steps.map { if (it is TripStep.Open) it.copy(lat = it.lat!! + 0.05) else it }, returnAlertAt = by)
        }
        model.changed(now)
        assertEquals(now, model.trip)
        assertEquals(by, alert.at)
        assertFalse("close to the old place, not to the new one", model.nearby)
        assertNull(model.guide)
        assertNull(model.wayFromHere)
        assertEquals("the way is asked for again", listOf(2), server.routesAsked)
        assertEquals(old, model.routes[1])

        // Standing where the old place was opens nothing.
        model.moved(spot)
        assertNull(model.place)
    }

    @Test
    fun `dropping all that is left makes this the last place`() = runTest {
        val model = depart()
        model.arrive()
        model.sealOpened()
        val now = model.trip!!
        model.changed(now.copy(steps = now.steps.take(1), canChat = false))
        assertEquals(1, model.place!!.seq)
        assertFalse("the seal has been opened already", model.sealed)
        assertNull(model.trip!!.heading)
    }
}
