package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ArriveMethod
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RealTripApiTest {

    private val server = MockWebServer().apply { start() }
    private val api = RealTripApi(server.url("/api/v1/").toString())

    @After fun tearDown() = server.shutdown()

    /** Answers with an example of the contract and returns what was asked. */
    private fun asked(example: String, ask: suspend TripApi.() -> Unit): RecordedRequest = runBlocking {
        server.enqueue(MockResponse().setHeader("Content-Type", "application/json").setBody(Contracts.example(example)))
        api.ask()
        server.takeRequest()
    }

    private fun failure(status: Int, body: String): Failure? = runBlocking {
        server.enqueue(MockResponse().setResponseCode(status).setBody(body))
        attempt { api.getTrip(CODE) }
    }

    private fun json(text: String) = Json.parseToJsonElement(text)

    @Test
    fun `every question goes where the contract says`() {
        val request = ContractJson.decodeFromString<GenerateRequest>(Contracts.example("generate_request"))
        val lines = listOf(
            asked("health_response") { getHealth() },
            asked("regions_response") { listRegions() },
            asked("generate_response_partial") { generateCourses(request) },
            asked("trip_create_response") { createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL)) },
            asked("trip_public") { getTrip(CODE) },
            asked("step_route") { getStepRoute(CODE, 2) },
            asked("arrive_response") { arriveStep(CODE, 2) },
            asked("mission_response") { submitMission(CODE, 2, MissionRequest("m", MissionAction.SKIP)) },
            asked("trip_public") { advanceTrip(CODE) },
            asked("trip_chat_response_ask") { chatTrip(CODE, TripChatRequest("바꿔 줘")) },
            asked("trip_public") { applyTripChange(CODE, "c-1") },
            asked("trip_summary") { getTripSummary(CODE) },
        ).map { it.requestLine.removeSuffix(" HTTP/1.1") }

        assertEquals(
            listOf(
                "GET /api/v1/health",
                "GET /api/v1/regions",
                "POST /api/v1/courses/generate",
                "POST /api/v1/trips",
                "GET /api/v1/trips/$CODE",
                "GET /api/v1/trips/$CODE/steps/2/route",
                "POST /api/v1/trips/$CODE/steps/2/arrive",
                "POST /api/v1/trips/$CODE/steps/2/mission",
                "POST /api/v1/trips/$CODE/advance",
                "POST /api/v1/trips/$CODE/chat",
                "POST /api/v1/trips/$CODE/changes/c-1/apply",
                "GET /api/v1/trips/$CODE/summary",
            ),
            lines,
        )
    }

    @Test
    fun `where the phone is goes in the body and not in the address`() {
        val example = ContractJson.decodeFromString<StepRouteRequest>(Contracts.example("step_route_request"))
        val sent = asked("step_route") { getStepRouteFromHere(CODE, 2, example) }
        assertEquals("POST /api/v1/trips/$CODE/steps/2/route HTTP/1.1", sent.requestLine)
        assertEquals(json(Contracts.example("step_route_request")), json(sent.body.readUtf8()))
    }

    @Test
    fun `the wish is sent the way the contract writes it`() {
        val example = Contracts.example("generate_request")
        val sent = asked("generate_response_full") { generateCourses(ContractJson.decodeFromString(example)) }
        // The language is always said, the example leaves it to the server.
        assertEquals(JsonObject(json(example).jsonObject + ("lang" to JsonPrimitive("ko"))), json(sent.body.readUtf8()))
        assertTrue(sent.getHeader("Content-Type")!!.startsWith("application/json"))
    }

    @Test
    fun `a position goes into the body and never into the address`() {
        val sent = asked("arrive_response") { arriveStep(CODE, 1, ArriveRequest(ArriveMethod.GEO, 36.5, 127.5)) }
        assertFalse("36.5" in sent.path!!)
        assertEquals(json("""{"method":"GEO","lat":36.5,"lng":127.5}"""), json(sent.body.readUtf8()))
    }

    @Test
    fun `the talk goes into the body and never into the address`() {
        val example = ContractJson.decodeFromString<TripChatRequest>(Contracts.example("trip_chat_request"))
        val sent = asked("trip_chat_response_proposal") { chatTrip(CODE, example) }
        assertEquals("/api/v1/trips/$CODE/chat", sent.path)
        assertEquals(json(Contracts.example("trip_chat_request")), json(sent.body.readUtf8()))
    }

    @Test
    fun `the button sends no position`() {
        val sent = asked("arrive_response") { arriveStep(CODE, 1) }
        assertEquals(json("""{"method":"BUTTON"}"""), json(sent.body.readUtf8()))
    }

    @Test
    fun `a photo travels as a form, everything else as JSON`() {
        val photo = asked("mission_response") {
            submitMission(CODE, 1, MissionRequest("m-1", MissionAction.DONE), "picture".toByteArray())
        }
        val form = photo.body.readUtf8()
        assertTrue(photo.getHeader("Content-Type")!!.startsWith("multipart/form-data"))
        assertTrue(Regex("name=\"mission_id\"\\s[\\s\\S]*?m-1").containsMatchIn(form))
        assertTrue(Regex("name=\"action\"\\s[\\s\\S]*?DONE").containsMatchIn(form))
        assertTrue(Regex("name=\"photo\"; filename=\"photo.jpg\"\\s+Content-Type: image/jpeg[\\s\\S]*?picture").containsMatchIn(form))
        assertFalse("name=\"answer\"" in form)

        val words = asked("mission_response") { submitMission(CODE, 1, MissionRequest("m-1", MissionAction.ANSWER, "답")) }
        assertEquals(json("""{"mission_id":"m-1","action":"ANSWER","answer":"답"}"""), json(words.body.readUtf8()))
    }

    @Test
    fun `what the server says went wrong is passed on`() {
        val failure = failure(404, """{"code":"TRIP_NOT_FOUND","message_ko":"없어요","message_en":"gone","request_id":"req_1"}""")!!
        assertEquals("없어요", failure.error!!.messageKo)
        assertEquals("to ask for help with", "req_1", failure.error.requestId)
        assertTrue(failure.tripGone)
    }

    @Test
    fun `an answer that is not from our server is no lost connection`() {
        listOf(failure(502, "<html>Bad Gateway</html>"), failure(404, """{"detail":"Not Found"}"""), failure(200, "<html>"))
            .forEach {
                assertNull(it!!.error)
                assertFalse(it.offline)
                assertFalse(it.tripGone)
            }
    }

    @Test
    fun `a server that is not there is a lost connection`() = runBlocking {
        server.shutdown()
        assertEquals(Failure(offline = true), attempt { api.getHealth() })
    }

    private companion object {
        const val CODE = "K7QF2M9X"
    }
}
