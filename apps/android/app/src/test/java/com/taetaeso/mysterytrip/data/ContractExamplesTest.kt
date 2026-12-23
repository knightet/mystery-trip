package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.BasePlaces
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.HealthResponse
import com.taetaeso.mysterytrip.data.model.MissionAction
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.RegionsResponse
import com.taetaeso.mysterytrip.data.model.ReturnRoute
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripChatResponse
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import com.taetaeso.mysterytrip.data.model.inSeoul
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.OffsetDateTime

class ContractExamplesTest {

    /** Unlike the app, refuses keys it does not know: a new contract field must be noticed here. */
    private val strict = Json { explicitNulls = true }

    private inline fun <reified T> parse(name: String): T = strict.decodeFromString(Contracts.example(name))

    @Test
    fun `every example the app uses fits a model`() {
        val parsed = mapOf(
            "health_response" to parse<HealthResponse>("health_response"),
            "regions_response" to parse<RegionsResponse>("regions_response"),
            "generate_request" to parse<GenerateRequest>("generate_request"),
            "generate_response_full" to parse<GenerateResponse>("generate_response_full"),
            "generate_response_partial" to parse<GenerateResponse>("generate_response_partial"),
            "generate_response_random" to parse<GenerateResponse>("generate_response_random"),
            "generate_response_mixed" to parse<GenerateResponse>("generate_response_mixed"),
            "trip_create_request" to parse<TripCreateRequest>("trip_create_request"),
            "trip_create_response" to parse<TripCreateResponse>("trip_create_response"),
            "trip_public" to parse<TripPublic>("trip_public"),
            "trip_public_partial" to parse<TripPublic>("trip_public_partial"),
            "arrive_request" to parse<ArriveRequest>("arrive_request"),
            "arrive_response" to parse<ArriveResponse>("arrive_response"),
            "mission_request" to parse<MissionRequest>("mission_request"),
            "mission_request_skip" to parse<MissionRequest>("mission_request_skip"),
            "mission_response" to parse<MissionResponse>("mission_response"),
            "mission_response_skip" to parse<MissionResponse>("mission_response_skip"),
            "step_route" to parse<StepRoute>("step_route"),
            "step_route_request" to parse<StepRouteRequest>("step_route_request"),
            "step_route_none" to parse<StepRoute>("step_route_none"),
            "departure_route" to parse<DepartureRoute>("departure_route"),
            "departure_route_none" to parse<DepartureRoute>("departure_route_none"),
            "base_places" to parse<BasePlaces>("base_places"),
            "base_places_none" to parse<BasePlaces>("base_places_none"),
            "generate_request_places" to parse<GenerateRequest>("generate_request_places"),
            "return_route" to parse<ReturnRoute>("return_route"),
            "trip_public_rides" to parse<TripPublic>("trip_public_rides"),
            "trip_summary" to parse<TripSummary>("trip_summary"),
            "trip_chat_request" to parse<TripChatRequest>("trip_chat_request"),
            "trip_chat_response_proposal" to parse<TripChatResponse>("trip_chat_response_proposal"),
            "trip_chat_response_ask" to parse<TripChatResponse>("trip_chat_response_ask"),
            "error" to parse<ApiError>("error"),
        )

        // agent_io_* is between the server and the AI pipeline, not for the app.
        val files = File(System.getProperty("contracts.dir"), "examples").list().orEmpty()
            .filterNot { it.startsWith("agent_io_") }
            .map { it.removeSuffix(".json") }
        assertEquals("an example has no model yet", files.toSet(), parsed.keys)
    }

    @Test
    fun `a card holds only what its reveal mode allows`() {
        parse<GenerateResponse>("generate_response_full").cards.forEach {
            assertNotNull(it.places)
            assertNull(it.categorySequence)
        }
        parse<GenerateResponse>("generate_response_partial").cards.forEach {
            assertNull(it.places)
            assertNotNull(it.categorySequence)
        }
        parse<GenerateResponse>("generate_response_random").cards.forEach {
            assertNull(it.places)
            assertNull(it.categorySequence)
        }
    }

    @Test
    fun `steps are locked, open or revealed`() {
        val steps = parse<TripPublic>("trip_public").steps

        assertTrue(steps.first() is TripStep.Open)
        assertEquals(listOf("2", "30", "33-1", "102"), (steps.first() as TripStep.Open).busNumbers)
        assertTrue(steps.drop(1).all { it is TripStep.Locked })
        assertEquals("성심당 본점", parse<ArriveResponse>("arrive_response").step.name)
    }

    @Test
    fun `places ahead are named only when the trip shows them from the start`() {
        fun names(example: String) = parse<TripPublic>(example).steps.map {
            when (it) {
                is TripStep.Locked -> it.name
                is TripStep.Open -> it.name
                is TripStep.Revealed -> it.name
            }
        }

        assertTrue(names("trip_public").none { it == null })
        assertTrue(names("trip_public_partial").all { it == null })
    }

    @Test
    fun `requests are written the way the contract asks`() {
        val request = strict.decodeFromString<GenerateRequest>(Contracts.example("generate_request"))
        val written = ContractJson.parseToJsonElement(ContractJson.encodeToString(request)).jsonObject
        val example = ContractJson.parseToJsonElement(Contracts.example("generate_request")).jsonObject
        assertEquals(example, JsonObject(written - "lang"))

        val skip = ContractJson.encodeToString(MissionRequest("id", MissionAction.SKIP))
        assertTrue("answer" !in skip && JsonNull.toString() !in skip)
        assertEquals("""{"method":"BUTTON"}""", ContractJson.encodeToString(ArriveRequest()))
    }

    @Test
    fun `an added server field does not break the app`() {
        val withExtra = Contracts.example("health_response").replace("}", ""","version":"9"}""")
        assertEquals("ok", ContractJson.decodeFromString<HealthResponse>(withExtra).status)
    }

    @Test
    fun `times are shown in Korea even when they arrive in another offset`() {
        assertEquals("16:45", OffsetDateTime.parse("2026-12-28T07:45:00Z").inSeoul())
        assertEquals("16:45", parse<TripPublic>("trip_public").returnAlertAt.inSeoul())
    }

    @Test
    fun `a ride to book ahead comes with official https sites`() {
        val rides = listOf("generate_response_full", "generate_response_partial", "generate_response_mixed")
            .flatMap { parse<GenerateResponse>(it).cards }
            .filter { it.bookingRecommended }
            .mapNotNull { it.outboundBus }
        assertTrue("the examples have a ride to book", rides.isNotEmpty())
        rides.flatMap { it.bookingSites }.forEach {
            assertTrue(it.url, it.url.startsWith("https://"))
            assertTrue(it.siteName.isNotBlank())
        }
    }

    @Test
    fun `the way to the first ride says when to leave`() {
        val way = parse<DepartureRoute>("departure_route")
        assertTrue(way.available)
        assertEquals("대전복합터미널", way.toTerminal)
        assertEquals(listOf("09:14", "09:45"), listOf(way.leaveBy?.inSeoul(), way.arriveBy?.inSeoul()))

        val none = parse<DepartureRoute>("departure_route_none")
        assertEquals("TOO_FAR", none.reason)
        assertTrue(none.legs.isEmpty())
        assertNull(none.leaveBy)
    }

    @Test
    fun `the rides out and home are read when a trip leaves Daejeon`() {
        val out = """{"mode":"시외버스","from_terminal":"대전복합터미널","to_terminal":"공주종합버스터미널",""" +
            """"depart_at":"2026-12-28T10:00:00+09:00","arrive_at":"2026-12-28T11:00:00+09:00","fare":6100}"""
        val home = """{"mode":"시외버스","from_terminal":"공주종합버스터미널","to_terminal":"대전복합터미널",""" +
            """"planned_depart_at":"2026-12-28T16:20:00+09:00","fare":null}"""
        val example = Contracts.example("trip_public")
        val trip = strict.decodeFromString<TripPublic>(
            example.replace(""""outbound_bus": null""", """"outbound_bus": $out""")
                .replace(""""return_bus": null""", """"return_bus": $home"""),
        )

        assertEquals("대전복합터미널", trip.outboundBus?.fromTerminal)
        assertEquals("11:00", trip.outboundBus?.arriveAt?.inSeoul())
        assertEquals("16:20", trip.returnBus?.plannedDepartAt?.inSeoul())
        assertNull("a fare the server does not know", trip.returnBus?.fare)
    }

    @Test
    fun `a trip that changes in Daejeon lists every ride in order`() {
        val trip = parse<TripPublic>("trip_public_rides")
        assertEquals(listOf("대전복합터미널", "부여시외버스터미널"), trip.ridesOut.map { it.toTerminal })
        assertEquals(listOf("부여시외버스터미널"), trip.ridesHome.map { it.fromTerminal })
        assertEquals("공주" to "대전", trip.startRegion to trip.endRegion)

        val older = trip.copy(outboundRides = null, returnRides = null)
        assertEquals(trip.ridesOut.take(1).map { it.copy(bookingSites = null) }, older.ridesOut)
        assertEquals("16:30", older.ridesHome.single().departAt.inSeoul())
        assertNull(older.ridesHome.single().arriveAt)
    }

    @Test
    fun `leaving for the planned ride is told apart from leaving for the last one`() {
        val trip = parse<TripPublic>("trip_public_rides")
        assertEquals("16:00", trip.earlierLeave?.inSeoul())
        assertNull("both are the same ride", trip.copy(plannedLeaveAt = trip.leaveLastPlaceBy).earlierLeave)
        assertNull("an older server", trip.copy(plannedLeaveAt = null).earlierLeave)
    }

    @Test
    fun `a trip inside Daejeon or from an older server has no rides`() {
        assertNull(parse<TripPublic>("trip_public").outboundBus)
        val older = Contracts.example("trip_public")
            .replace(Regex(""",\s*"outbound_bus": null,\s*"return_bus": null"""), "")
        assertTrue("outbound_bus" !in older)
        val trip = strict.decodeFromString<TripPublic>(older)
        assertNull(trip.outboundBus)
        assertNull(trip.returnBus)
    }

    @Test
    fun `names of choices come from the team config`() {
        val catalog = Catalog.load(Contracts::config)

        assertEquals(RevealMode.entries, catalog.revealModes.map { it.code })
        assertEquals("Buyeo", catalog.region("부여", english = true))
        assertEquals("맛집·카페", catalog.category("맛집·카페", english = false))
        assertEquals("a name the config does not know is shown as sent", "새 분류", catalog.category("새 분류", english = true))
    }
}
