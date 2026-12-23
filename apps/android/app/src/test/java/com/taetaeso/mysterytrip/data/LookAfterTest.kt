package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate

class LookAfterTest {

    private val card = ContractJson.decodeFromString<GenerateResponse>(Contracts.example("generate_response_partial")).cards.first()
    private val example = ContractJson.decodeFromString<TripCreateResponse>(Contracts.example("trip_create_response")).trip
    private val today = LocalDate.of(2026, 12, 23)

    private class Alert : ReturnAlert {
        val watched = mutableListOf<String>()
        override fun watch(trip: TripPublic) { watched += trip.shareCode }
        override fun forget(code: String) = Unit
    }

    private class Server(private val trips: Map<String, TripPublic>) : TripApi by FakeTripApi(readExample = Contracts::example) {
        override suspend fun getTrip(code: String): TripPublic = trips.getValue(code)
    }

    private val alert = Alert()

    private fun trip(code: String, status: TripStatus = TripStatus.READY) = example.copy(shareCode = code, status = status)

    @Test
    fun `the trips of today and later are offered the alarm without their cards`() = runTest {
        val diary = TripDiary(MemoryStore(TripDiary.Page()))
        diary.begin("TODAY", card, TripWish(date = today), stops = 4)
        diary.begin("LATER", card, TripWish(date = today.plusDays(2)), stops = 4)

        lookAfterTrips(today, diary, alert, Server(mapOf("TODAY" to trip("TODAY"), "LATER" to trip("LATER"))))

        assertEquals(listOf("TODAY", "LATER"), alert.watched)
    }

    @Test
    fun `a trip of an older diary gets its day without its card`() = runTest {
        val diary = TripDiary(MemoryStore(TripDiary.Page(code = "OLD")))
        diary.open()

        lookAfterTrips(today, diary, alert, Server(mapOf("OLD" to trip("OLD"))))

        assertEquals(example.tripDate, diary.trips.single().date)
        assertEquals(listOf("OLD"), alert.watched)
    }
}
