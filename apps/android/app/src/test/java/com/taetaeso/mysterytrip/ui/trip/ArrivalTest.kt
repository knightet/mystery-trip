package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.model.ArriveMethod
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.location.Position
import java.time.LocalDate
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

/** Every step is at the same spot, which stands for places next to each other. */
@OptIn(ExperimentalCoroutinesApi::class)
class ArrivalTest {

    private class Server(private val fake: TripApi) : TripApi by fake {
        var online = true
        val asked = mutableListOf<ArriveRequest>()

        override suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest) =
            if (online) fake.arriveStep(code, seq, request).also { asked += request } else throw IOException()
    }

    private object NoAlert : ReturnAlert {
        override fun watch(trip: TripPublic) = Unit
        override fun forget(code: String) = Unit
    }

    private val server = Server(
        FakeTripApi { name ->
            Contracts.example(name).replace("\"lat\": null", "\"lat\": 36.33").replace("\"lng\": null", "\"lng\": 127.43")
        },
    )

    private suspend fun depart(api: TripApi = server): TripViewModel {
        val code = api.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)).shareCode
        return TripViewModel(api, TripDiary(MemoryStore(TripDiary.Page())), NoAlert, arrivalRadius = 100, code)
    }

    /** @param metres north of the place */
    private fun TripViewModel.at(metres: Int, accuracy: Int = 10) = moved(Position(36.33 + metres / 111_195.0, 127.43, accuracy.toFloat()))

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `it is far away only when the phone is known to be`() = runTest {
        val model = depart()
        assertFalse(model.farAway)
        model.at(5_000)
        assertTrue(model.farAway)
        // It may be within reach, for all the phone knows.
        model.at(300, accuracy = 250)
        assertFalse(model.farAway)

        val there = depart()
        there.at(20)
        assertFalse(there.farAway)
        assertTrue(there.nearby)
    }

    @Test
    fun `the days until the trip count down to its day and end with the first place`() = runTest {
        val model = depart()
        val trip = model.trip!!
        val day = LocalDate.parse(trip.tripDate)
        assertEquals(3, trip.daysUntil(day.minusDays(3)))
        assertEquals(1, trip.daysUntil(day.minusDays(1)))
        assertEquals(0, trip.daysUntil(day))
        assertEquals(0, trip.daysUntil(day.plusDays(1)))
        model.arrive()
        assertEquals(0, model.trip!!.daysUntil(day.minusDays(1)))
    }

    @Test
    fun `the step bar fills as the traveller gets closer, but not to the end`() = runTest {
        val model = depart()
        assertNull(model.wayGone)
        model.at(1_000)
        assertEquals(0f, model.wayGone!!, 0.01f)
        model.at(500)
        assertEquals(0.5f, model.wayGone!!, 0.01f)
        model.at(150)
        assertEquals(0.85f, model.wayGone!!, 0.01f)
        // Farther than where it started is nothing gone, not less than nothing.
        model.at(2_000)
        assertEquals(0f, model.wayGone!!, 0.01f)
        assertNull(model.place)
    }

    @Test
    fun `only arriving fills the step bar`() {
        assertEquals(MOST_GONE, wayGone(from = 1_000.0, left = 1.0), 0f)
        assertEquals(MOST_GONE, wayGone(from = 0.0, left = 0.0), 0f)
        assertEquals(0.25f, wayGone(from = 400.0, left = 300.0), 0.001f)
    }

    @Test
    fun `the place opens when the traveller walks up to it`() = runTest {
        val model = depart()
        model.at(500)
        model.at(150)
        assertNull(model.place)
        model.at(90)
        assertEquals(1, model.place!!.seq)
        assertTrue(model.sealed)

        val sent = server.asked.single()
        assertEquals(ArriveMethod.GEO, sent.method)
        assertEquals(127.43, sent.lng!!, 0.0)
    }

    @Test
    fun `a place next door waits for the button`() = runTest {
        val model = depart()
        model.at(20)
        assertNull(model.place)
        assertTrue(model.nearby)
        model.arrive()
        assertNotNull(model.place)
        assertEquals("the position stays on the phone", ArriveRequest(), server.asked.single())

        model.skipStep()
        assertEquals(2, model.trip!!.heading!!.seq)
        assertFalse("nothing known about the next place yet", model.nearby)
        model.at(20)
        assertNull("the tags have to be seen first", model.place)
    }

    @Test
    fun `a position that may be wrong opens nothing`() = runTest {
        val model = depart()
        model.at(120, accuracy = 40) // might be inside already
        model.at(90)
        assertNull(model.place)

        model.at(500)
        model.at(0, accuracy = 300)
        assertNull(model.place)
        assertTrue(server.asked.isEmpty())
    }

    @Test
    fun `without the server it is left to the button`() = runTest {
        val model = depart()
        server.online = false
        model.at(500)
        model.at(50)
        assertNull(model.place)
        assertNull("the traveller did not ask for anything", model.failure)
        assertTrue(model.nearby)

        server.online = true
        model.at(40)
        assertNull(model.place)
        model.arrive()
        assertNotNull(model.place)
    }

    @Test
    fun `nothing happens without the position of the place`() = runTest {
        val model = depart(FakeTripApi(readExample = Contracts::example))
        model.at(500)
        model.at(0)
        assertNull(model.place)
        assertFalse(model.nearby)
    }

    @Test
    fun `the radius comes from the contract`() {
        assertEquals(100, Catalog.load(Contracts::config).arrivalRadius)
    }

    @Test
    fun `distances are in metres`() {
        // Daejeon station to the old provincial hall, about 1.1 km
        assertEquals(1_130.0, Position(36.3323, 127.4342, 5f).distanceTo(36.3268, 127.4236), 40.0)
    }
}
