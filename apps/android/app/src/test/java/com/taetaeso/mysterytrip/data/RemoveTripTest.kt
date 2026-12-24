package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.alert.OneAlarm
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.IOException
import java.time.Clock
import java.time.LocalDate
import java.time.ZoneOffset

class RemoveTripTest {

    private val card = ContractJson.decodeFromString<GenerateResponse>(Contracts.example("generate_response_partial")).cards.first()
    private val example = ContractJson.decodeFromString<TripCreateResponse>(Contracts.example("trip_create_response")).trip
    private val noon = example.returnAlertAt.withHour(12)

    private class Phone : OneAlarm.Phone {
        override var waking: OneAlarm.Waking? = null
        var ringsFor: String? = null
        override fun wake(trip: TripPublic) { ringsFor = trip.shareCode }
        override fun cancel() { ringsFor = null }
        override fun dismiss(code: String) = Unit
    }

    private class Server(private val trips: Map<String, TripPublic>) : TripApi by FakeTripApi(readExample = Contracts::example) {
        var online = true
        var whileAsked: suspend (String) -> Unit = {}
        override suspend fun getTrip(code: String): TripPublic {
            if (!online) throw IOException()
            whileAsked(code)
            return trips.getValue(code)
        }
    }

    private val phone = Phone()
    private val alarm = OneAlarm(phone, Clock.fixed(noon.toInstant(), ZoneOffset.UTC))
    private val diary = TripDiary(MemoryStore(TripDiary.Page()))

    private fun trip(code: String, daysAhead: Long, status: TripStatus = TripStatus.READY) =
        example.copy(shareCode = code, status = status, returnAlertAt = noon.withHour(17).plusDays(daysAhead))

    private suspend fun keep(vararg trips: TripPublic): Server {
        trips.forEach {
            diary.begin(it.shareCode, card, TripWish(date = LocalDate.of(2026, 12, 28)), stops = 4)
            alarm.watch(it)
        }
        return Server(trips.associateBy { it.shareCode })
    }

    @Test
    fun `the next trip to head home gets the alarm of a deleted one`() = runTest {
        val server = keep(trip("TODAY", 0), trip("LATER", 2), trip("SOON", 1))
        assertEquals("TODAY", phone.ringsFor)

        removeTrip("TODAY", diary, alarm, server)

        assertEquals(setOf("LATER", "SOON"), diary.trips.map { it.code }.toSet())
        assertEquals("SOON", phone.ringsFor)
    }

    @Test
    fun `deleting another trip leaves the alarm where it was`() = runTest {
        val server = keep(trip("TODAY", 0), trip("LATER", 2))
        removeTrip("LATER", diary, alarm, server)
        assertEquals("TODAY", phone.ringsFor)
    }

    @Test
    fun `a trip deleted while it was being asked about does not ring`() = runTest {
        val server = keep(trip("TODAY", 0), trip("LATER", 2))
        server.whileAsked = { code ->
            alarm.forget(code)
            diary.forget(code)
        }
        removeTrip("TODAY", diary, alarm, server)
        assertNull(phone.ringsFor)
    }

    @Test
    fun `a later trip gets the alarm once the sooner one has let go of it`() = runTest {
        val server = keep(trip("LATER", 2), trip("TODAY", 0))
        alarm.forget("TODAY") // the traveller finished it
        diary.forget("TODAY")
        armTrips(diary.trips, diary, alarm, server)
        assertEquals("LATER", phone.ringsFor)
    }

    @Test
    fun `a trip that is over gets no alarm`() = runTest {
        val server = keep(trip("TODAY", 0), trip("OVER", 1, TripStatus.FINISHED))
        removeTrip("TODAY", diary, alarm, server)
        assertNull(phone.ringsFor)
    }

    @Test
    fun `without a network the trip is deleted all the same`() = runTest {
        val server = keep(trip("TODAY", 0), trip("LATER", 2))
        server.online = false
        removeTrip("TODAY", diary, alarm, server)
        assertEquals(listOf("LATER"), diary.trips.map { it.code })
        assertNull(phone.ringsFor)
    }
}
