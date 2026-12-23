package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.data.ApiException
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ChatRole
import com.taetaeso.mysterytrip.data.model.ChatTurn
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripChatResponse
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.ui.trip.ChangeViewModel.Work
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
class ChangeViewModelTest {

    private class Server(private val fake: TripApi = FakeTripApi(readExample = Contracts::example)) : TripApi by fake {
        val asked = mutableListOf<TripChatRequest>()
        var problem: Exception? = null
        var gate: CompletableDeferred<Unit>? = null

        override suspend fun chatTrip(code: String, request: TripChatRequest): TripChatResponse {
            asked += request
            gate?.await()
            problem?.let { throw it }
            return fake.chatTrip(code, request)
        }

        override suspend fun applyTripChange(code: String, changeId: String): TripPublic {
            problem?.let { throw it }
            return fake.applyTripChange(code, changeId)
        }
    }

    private val server = Server()
    private var changed: TripPublic? = null
    private var gone = 0

    private suspend fun talk(): ChangeViewModel {
        val code = server.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)).shareCode
        server.arriveStep(code, 1)
        return ChangeViewModel(server, code)
    }

    private fun ChangeViewModel.take() = take(onChanged = { changed = it }, onGone = { gone++ })

    @Before fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun `a question back, then a proposal, then the change`() = runTest {
        val talk = talk()
        talk.write("일정을 바꾸고 싶어")
        talk.send("ko")
        assertEquals("", talk.words)
        assertNull(talk.open)

        talk.send("ko", "응, 실내로")
        assertEquals(listOf(ChatRole.USER, ChatRole.GUIDE, ChatRole.USER, ChatRole.GUIDE), talk.lines.map { it.role })
        assertEquals(
            listOf(ChatTurn(ChatRole.USER, "일정을 바꾸고 싶어"), ChatTurn(ChatRole.GUIDE, talk.lines[1].text)),
            server.asked.last().history,
        )
        assertEquals("ko", server.asked.last().lang)
        assertNotNull(talk.open)
        assertNull("nothing has changed yet", changed)

        val by = talk.open!!.leaveLastPlaceBy
        talk.take()
        assertEquals(by, changed!!.leaveLastPlaceBy)
        assertTrue("the talk is over", talk.lines.isEmpty() && talk.open == null)
    }

    @Test
    fun `only the last few turns go along, each cut to what the contract allows`() = runTest {
        val talk = talk()
        repeat(4) { talk.send("ko", "바꿔 줘 $it") }
        assertEquals(TripChatRequest.MAX_TURNS, server.asked.last().history.size)
        talk.write("가".repeat(300))
        assertEquals(TripChatRequest.MAX_CHARS, talk.words.length)
    }

    @Test
    fun `without a connection the words stay to be sent again`() = runTest {
        val talk = talk()
        server.problem = IOException()
        talk.write("실내로 바꿔 줘")
        talk.send("ko")
        assertEquals("실내로 바꿔 줘", talk.words)
        assertTrue(talk.lines.isEmpty() && talk.failure!!.offline && talk.work == Work.NONE)

        server.problem = null
        talk.send("ko")
        assertNull(talk.failure)
        assertEquals(2, talk.lines.size)
    }

    @Test
    fun `nothing is sent twice while waiting, and closing ends the wait`() = runTest {
        val talk = talk()
        server.gate = CompletableDeferred()
        talk.send("ko", "바꿔 줘")
        talk.send("ko", "바꿔 줘")
        assertEquals(1, server.asked.size)
        assertEquals(Work.ASKING, talk.work)

        talk.clear()
        server.gate!!.complete(Unit)
        assertTrue(talk.lines.isEmpty() && talk.open == null && talk.work == Work.NONE)
    }

    @Test
    fun `a proposal that no longer works out sends for the trip again`() = runTest {
        val talk = talk()
        talk.send("ko", "바꿔 줘")
        server.problem = ApiException(ApiError("CHANGE_GONE", "x", "x"))
        talk.take()
        assertEquals(1, gone)
        assertNull(changed)
        assertNull(talk.open)
        assertEquals("CHANGE_GONE", talk.failure!!.error!!.code)
        assertEquals("the talk goes on", 2, talk.lines.size)
    }

    @Test
    fun `a lost connection leaves the proposal open`() = runTest {
        val talk = talk()
        talk.send("ko", "바꿔 줘")
        server.problem = IOException()
        talk.take()
        assertNotNull(talk.open)
        server.problem = null
        talk.take()
        assertNotNull(changed)
    }

    @Test
    fun `turning down leaves everything as it is`() = runTest {
        val talk = talk()
        talk.send("ko", "바꿔 줘")
        talk.turnDown()
        talk.take()
        assertNull(changed)
        assertEquals(2, talk.lines.size)
    }
}
