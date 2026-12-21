package com.taetaeso.mysterytrip.ui.generating

import com.taetaeso.mysterytrip.data.ApiException
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.ui.generating.GeneratingViewModel.Stage
import com.taetaeso.mysterytrip.ui.generating.GeneratingViewModel.State
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Before
import org.junit.Test
import java.io.IOException
import java.time.LocalDate
import kotlin.time.Duration.Companion.seconds

@OptIn(ExperimentalCoroutinesApi::class)
class GeneratingViewModelTest {

    /** Takes 20 seconds, and fails with [problem] at the end when there is one. */
    private class SlowServer(
        private val fake: TripApi = FakeTripApi(20.seconds, Contracts::example),
    ) : TripApi by fake {
        var problem: Exception? = null

        override suspend fun generateCourses(request: GenerateRequest): GenerateResponse {
            val answer = fake.generateCourses(request)
            problem?.let { throw it }
            return answer
        }
    }

    private val server = SlowServer()
    private val planner = CoursePlanner(server)

    @Before fun setUp() = Dispatchers.setMain(StandardTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    private fun open(): GeneratingViewModel {
        planner.begin(TripWish(date = LocalDate.of(2026, 12, 28)))
        return GeneratingViewModel(planner, "ko")
    }

    @Test
    fun `the words change while waiting and then the courses are there`() = runTest {
        val model = open()
        runCurrent()
        assertEquals(State.Working(Stage.PICKING), model.state)
        advanceTimeBy(3.seconds)
        assertEquals(State.Working(Stage.CHECKING), model.state)
        advanceTimeBy(13.seconds)
        assertEquals(State.Working(Stage.ALMOST), model.state)
        advanceTimeBy(5.seconds)
        assertEquals(State.Done, model.state)
        assertNotNull(planner.offer)
    }

    @Test
    fun `after a failure it can be tried again, still with all redraws`() = runTest {
        server.problem = IOException()
        val model = open()
        advanceTimeBy(21.seconds)
        assertEquals(State.Failed(Failure(offline = true)), model.state)

        server.problem = null
        model.generate()
        advanceTimeBy(21.seconds)
        assertEquals(State.Done, model.state)
        assertEquals(3, planner.redrawsLeft)
    }

    @Test
    fun `what the server says is passed on`() = runTest {
        val error = ApiError(code = "GENERATION_FAILED", messageKo = "실패", messageEn = "failed")
        server.problem = ApiException(error)
        val model = open()
        advanceTimeBy(21.seconds)
        assertEquals(State.Failed(Failure(error)), model.state)
    }

    @Test
    fun `without a wish there is nothing to wait for`() = runTest {
        assertEquals(State.NothingToDo, GeneratingViewModel(planner, "ko").state)
    }
}
