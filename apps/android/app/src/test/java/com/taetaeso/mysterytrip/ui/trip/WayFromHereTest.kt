package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.location.Position
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException

@OptIn(ExperimentalCoroutinesApi::class)
class WayFromHereTest {

    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        var online = true
        var tooFar = false
        val asked = mutableListOf<Pair<Int, Double>>()

        override suspend fun getStepRouteFromHere(code: String, seq: Int, request: StepRouteRequest): StepRoute {
            asked += seq to request.lat
            if (!online) throw IOException()
            val route = fake.getStepRouteFromHere(code, seq, request)
            return if (tooFar) route.copy(available = false, reason = "TOO_FAR", legs = emptyList()) else route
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

    private fun at(lat: Double) = Position(lat, 127.38, 10f)

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `the first step gets a way once the traveller says where they are`() = runTest {
        val model = depart()
        assertNull("nothing says where it would begin", model.wayAhead)
        model.findWayFromHere(at(36.35))

        assertEquals(listOf(1 to 36.35), server.asked)
        assertTrue(model.wayAhead!!.available)
        assertEquals(36.35, model.here!!.lat, 0.0)
        assertFalse(model.findingWay)
    }

    @Test
    fun `asking again starts from the new position`() = runTest {
        val model = depart()
        model.findWayFromHere(at(36.35))
        model.findWayFromHere(at(36.34))
        assertEquals(listOf(1 to 36.35, 1 to 36.34), server.asked)
    }

    @Test
    fun `the way does not outlive its step`() = runTest {
        val model = depart()
        model.findWayFromHere(at(36.35))
        model.skipStep()
        assertNull(model.wayFromHere)
        assertEquals("back to the way from the last place", model.routes[2], model.wayAhead)
    }

    @Test
    fun `too far away says so and keeps the way there was`() = runTest {
        val model = depart()
        model.skipStep()
        server.tooFar = true
        model.findWayFromHere(at(37.55))
        assertEquals(R.string.route_too_far, model.wayFromHere!!.reasonText())
        assertEquals(model.routes[2], model.wayAhead)
    }

    @Test
    fun `without a connection the trip goes on`() = runTest {
        val model = depart()
        server.online = false
        model.findWayFromHere(at(36.35))
        assertNotNull(model.wayFailure)
        assertNull(model.failure)
        assertFalse(model.findingWay)
        server.online = true
        model.findWayFromHere(at(36.35))
        assertNull(model.wayFailure)
    }
}
