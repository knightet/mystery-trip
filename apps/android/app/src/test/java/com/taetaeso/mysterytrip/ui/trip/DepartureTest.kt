package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Base
import com.taetaeso.mysterytrip.data.BaseMemory
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.MapPoint
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.ui.guide.Goal
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException

@OptIn(ExperimentalCoroutinesApi::class)
class DepartureTest {

    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        var online = true
        val asked = mutableListOf<DepartureRouteRequest>()

        override suspend fun getDepartureRoute(code: String, request: DepartureRouteRequest): DepartureRoute {
            asked += request
            if (!online) throw IOException()
            return fake.getDepartureRoute(code, request)
        }
    }

    private val server = Server()

    private suspend fun depart(bases: (String) -> BaseMemory = { BaseMemory() }): TripViewModel {
        val code = server.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)).shareCode
        val alert = object : ReturnAlert {
            override fun watch(trip: TripPublic) = Unit
            override fun forget(code: String) = Unit
        }
        return TripViewModel(server, TripDiary(MemoryStore(TripDiary.Page())), alert, 100, code, bases = bases(code))
    }

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `only one kind of starting point is sent`() {
        assertEquals("""{"query":"충남대학교"}""", ContractJson.encodeToString(DepartureRouteRequest.typed("  충남대학교 ")))
        assertEquals("""{"lat":36.37,"lng":127.35}""", ContractJson.encodeToString(DepartureRouteRequest.here(36.37, 127.35)))
        assertEquals(DepartureRouteRequest.MAX_QUERY, DepartureRouteRequest.typed("가".repeat(80)).query!!.length)
    }

    @Test
    fun `a place typed in Daejeon gets the way to the first ride`() = runTest {
        val model = depart()
        model.findDeparture(DepartureRouteRequest.typed("충남대학교"))

        assertEquals(listOf(DepartureRouteRequest(query = "충남대학교")), server.asked)
        val way = model.departure!!
        assertTrue(way.available)
        assertEquals("09:14", way.leaveBy!!.inSeoul())
        assertFalse(model.findingDeparture)
        assertNull(model.departureFailure)
    }

    @Test
    fun `a start out of Daejeon gets no way and says why`() = runTest {
        val model = depart()
        model.findDeparture(DepartureRouteRequest.typed("서울역"))

        val way = model.departure!!
        assertFalse(way.available)
        assertEquals(R.string.departure_too_far, way.reasonText())
        assertTrue(way.legs.isEmpty())
    }

    private val home = Base("대전", "집", MapPoint(36.37, 127.35))

    @Test
    fun `the way from the chosen start is there without asking`() = runTest {
        val model = depart { code -> BaseMemory().apply { keep(code, start = home) } }
        assertEquals(listOf(DepartureRouteRequest.here(36.37, 127.35)), server.asked)
        assertTrue(model.departure!!.available)
    }

    @Test
    fun `without a chosen spot nothing is asked until one is chosen`() = runTest {
        val model = depart()
        assertTrue(server.asked.isEmpty())
        model.startFrom(home)
        assertEquals(1, server.asked.size)
        assertEquals("집", model.start?.name)
        assertTrue(model.departure!!.available)
    }

    @Test
    fun `being led from elsewhere leaves the way from the start alone`() = runTest {
        val model = depart { code -> BaseMemory().apply { keep(code, start = home) } }
        val before = model.departure
        model.startGuide(Goal.TERMINAL, Position(36.33, 127.43, 5f))
        assertEquals(2, server.asked.size)
        assertTrue(before === model.departure)
        assertTrue(model.guide != null)
    }

    @Test
    fun `the stage follows the rides`() {
        assertEquals("nothing to ride", 0, stageAt(emptyList(), emptyList()))
        assertEquals("not left yet", 0, stageAt(listOf(false, false), listOf(false, false)))
        assertEquals("on the first", 1, stageAt(listOf(true, false), listOf(false, false)))
        assertEquals("changing", 2, stageAt(listOf(true, false), listOf(true, false)))
        assertEquals("all done", 3, stageAt(listOf(true, true), listOf(true, true)))
    }

    @Test
    fun `without the server it can be asked again`() = runTest {
        val model = depart()
        server.online = false
        model.findDeparture(DepartureRouteRequest.here(36.37, 127.35))
        assertTrue(model.departureFailure!!.offline)
        assertNull(model.departure)

        server.online = true
        model.findDeparture(DepartureRouteRequest.here(36.37, 127.35))
        assertNull(model.departureFailure)
        assertTrue(model.departure!!.available)
    }

    @Test
    fun `only what the traveller can change gets its own words`() {
        val none = ContractJson.decodeFromString<DepartureRoute>(Contracts.example("departure_route_none"))
        assertEquals(R.string.departure_not_found, none.copy(reason = "ORIGIN_NOT_FOUND").reasonText())
        listOf("NO_KEY", "NO_COORDS", "NOT_FOUND", "LIMIT", "UPSTREAM_ERROR", null).forEach {
            assertEquals(R.string.departure_unavailable, none.copy(reason = it).reasonText())
        }
    }
}
