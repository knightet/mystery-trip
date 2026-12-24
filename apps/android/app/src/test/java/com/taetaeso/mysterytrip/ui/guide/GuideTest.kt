package com.taetaeso.mysterytrip.ui.guide

import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.ui.trip.TripViewModel
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException

@OptIn(ExperimentalCoroutinesApi::class)
class GuideTest {

    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        var online = true
        var tooFar = false
        var held: CompletableDeferred<Unit>? = null
        var asked = 0
        var legs: List<RouteLeg> = listOf(walk(0 to 0, 0 to 1000))

        override suspend fun getStepRouteFromHere(code: String, seq: Int, request: StepRouteRequest): StepRoute {
            asked++
            held?.await()
            if (!online) throw IOException()
            val route = fake.getStepRouteFromHere(code, seq, request)
            return if (tooFar) route.copy(available = false, reason = "TOO_FAR", legs = emptyList()) else route.copy(legs = legs)
        }

        override suspend fun getDepartureRoute(code: String, request: DepartureRouteRequest): DepartureRoute {
            asked++
            return fake.getDepartureRoute(code, request).copy(legs = legs)
        }
    }

    private val server = Server()

    private suspend fun depart(): TripViewModel {
        val code = server.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)).shareCode
        val alert = object : ReturnAlert {
            override fun watch(trip: TripPublic) = Unit
            override fun forget(code: String) = Unit
        }
        return TripViewModel(server, TripDiary(MemoryStore(TripDiary.Page())), alert, 100, code)
    }

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `it leads along the way as the traveller moves`() = runTest {
        val model = depart()
        assertNull(model.guide)
        model.startGuide(Goal.PLACE, seen(0, 0))
        assertEquals(Cue.Finish(1000), model.guide!!.cue)
        model.moved(seen(5, 400))
        assertEquals(Cue.Finish(600), model.guide!!.cue)
        assertEquals(1, server.asked)
    }

    @Test
    fun `off the way for a while, it finds another one by itself`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        repeat(2) { model.moved(seen(150, 200)) }
        assertEquals("once or twice may be the phone", 1, server.asked)
        server.legs = listOf(walk(150 to 200, 150 to 700))
        model.moved(seen(150, 200))
        assertEquals(2, server.asked)
        assertEquals(Cue.Finish(500), model.guide!!.cue)
    }

    @Test
    fun `a way that starts beside the traveller is not asked for again and again`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(150, 200))
        repeat(20) { model.moved(seen(150, 200 + it)) }
        assertEquals(1, server.asked)
    }

    @Test
    fun `on a bus that goes its own way it does not ask every few seconds`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        repeat(300) { model.moved(seen(500 + 20 * it, 200)) } // ten minutes, two seconds apart
        assertTrue("asked ${server.asked} times", server.asked in 3..8)
    }

    @Test
    fun `without a connection the old way stays`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        server.online = false
        repeat(10) { model.moved(seen(150, 200)) }
        assertEquals(2, server.asked)
        assertNotNull(model.guide)
        assertNotNull(model.wayFailure)
    }

    @Test
    fun `a position nobody can rely on changes nothing`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        repeat(5) { model.moved(seen(400, 400, accuracy = 80f)) }
        assertEquals(Cue.Finish(1000), model.guide!!.cue)
        assertEquals(1, server.asked)
    }

    @Test
    fun `it does not start when there is no way`() = runTest {
        val model = depart()
        server.tooFar = true
        model.startGuide(Goal.PLACE, seen(0, 0))
        assertNull(model.guide)
        assertEquals("TOO_FAR", model.wayFromHere!!.reason)
    }

    @Test
    fun `ended by the traveller, an answer still on its way does not bring it back`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        server.held = CompletableDeferred()
        repeat(3) { model.moved(seen(150, 200)) }
        model.stopGuide()
        server.held!!.complete(Unit)
        assertNull(model.guide)
    }

    @Test
    fun `it is over when the place opens and does not lead to the next one`() = runTest {
        val model = depart()
        model.startGuide(Goal.PLACE, seen(0, 0))
        model.arrive()
        assertNotNull(model.place)
        assertNull(model.guide)
        model.skipStep()
        assertNull(model.guide)
    }

    @Test
    fun `it leads to the first ride as well`() = runTest {
        val model = depart()
        model.startGuide(Goal.TERMINAL, seen(0, 0))
        assertEquals(Goal.TERMINAL, model.guide!!.goal)
        repeat(3) { model.moved(seen(150, 200)) }
        assertEquals("another way to the terminal", 2, server.asked)
        assertEquals(Goal.TERMINAL, model.guide!!.goal)
    }
}
