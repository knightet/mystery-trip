package com.taetaeso.mysterytrip.ui.courses

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.MemoryStore
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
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
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException
import java.time.LocalDate

@OptIn(ExperimentalCoroutinesApi::class)
class CoursesViewModelTest {

    /** The fake server, with a line that can be cut and a memory of what was asked. */
    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        var online = true
        val asked = mutableListOf<GenerateRequest>()
        val created = mutableListOf<TripCreateRequest>()

        override suspend fun generateCourses(request: GenerateRequest): GenerateResponse {
            if (!online) throw IOException()
            asked += request
            return fake.generateCourses(request)
        }

        override suspend fun createTrip(request: TripCreateRequest): TripCreateResponse {
            if (!online) throw IOException()
            created += request
            return fake.createTrip(request)
        }
    }

    private val server = Server()
    private val planner = CoursePlanner(server)
    private val diary = TripDiary(MemoryStore(TripDiary.Page()))

    private suspend fun arrive(): CoursesViewModel {
        planner.begin(TripWish(date = LocalDate.of(2026, 12, 28)))
        planner.generate("ko")
        return CoursesViewModel(planner, server, diary)
    }

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `looking into hats decides nothing`() = runTest {
        val model = arrive()
        model.show(0)
        model.hide()
        model.show(2)

        assertEquals(setOf(0, 2), model.seen)
        assertTrue(server.created.isEmpty())
        assertNull(model.tripCode)
    }

    @Test
    fun `leaving makes a trip of the course on show`() = runTest {
        val model = arrive()
        model.show(2)
        model.leave()

        assertEquals(model.offer!!.cards[2].index, server.created.single().planIndex)
        assertNotNull(model.tripCode)
        val kept = diary.trips.single()
        assertEquals(model.tripCode, kept.code)
        assertEquals(model.offer!!.cards[2], kept.course)
        // From the wish, since the card does not carry them.
        assertEquals(listOf("2026-12-28", "09:30"), listOf(kept.date, kept.departAt))
        assertEquals(2, kept.people)
        assertNotNull(kept.stops)
    }

    @Test
    fun `three redraws, each with a new seed and unopened hats`() = runTest {
        val model = arrive()
        model.show(1)
        model.hide()
        repeat(3) { model.redraw("ko") }

        assertEquals(0, model.redrawsLeft)
        assertTrue(model.seen.isEmpty())
        assertNull(server.asked.first().seed)
        assertEquals(3, server.asked.drop(1).mapNotNull { it.seed }.distinct().size)
    }

    @Test
    fun `a redraw says which courses were just shown`() = runTest {
        val model = arrive()
        val first = model.offer!!.generationId
        model.redraw("ko")

        assertEquals(listOf(null, first), server.asked.map { it.redrawOf })
    }

    @Test
    fun `a redraw that fails keeps the courses and is not counted`() = runTest {
        val model = arrive()
        val before = model.offer
        model.show(1)
        model.hide()
        server.online = false
        model.redraw("ko")

        assertSame(before, model.offer)
        assertEquals(3, model.redrawsLeft)
        assertEquals(setOf(1), model.seen)
        assertNotNull(model.failure)
    }

    @Test
    fun `a trip that could not be made can be tried again`() = runTest {
        val model = arrive()
        model.show(0)
        server.online = false
        model.leave()
        assertNotNull(model.failure)
        assertEquals(0, model.shown)

        server.online = true
        model.leave()
        assertNull(model.failure)
        assertNotNull(model.tripCode)
    }

    @Test
    fun `nothing is offered when the app was closed in between`() {
        assertNull(CoursesViewModel(CoursePlanner(server), server, diary).offer)
    }
}
