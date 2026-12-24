package com.taetaeso.mysterytrip.alert

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.Clock
import java.time.ZoneOffset

class OneAlarmTest {

    private val example = ContractJson.decodeFromString<TripCreateResponse>(Contracts.example("trip_create_response")).trip
    private val noon = example.returnAlertAt.withHour(12)

    private class Phone : OneAlarm.Phone {
        override var waking: OneAlarm.Waking? = null
        var ringsFor: String? = null
        val dismissed = mutableListOf<String>()
        override fun wake(trip: TripPublic) { ringsFor = trip.shareCode }
        override fun cancel() { ringsFor = null }
        override fun dismiss(code: String) { dismissed += code }
    }

    private val phone = Phone()
    private val alarm = OneAlarm(phone, Clock.fixed(noon.toInstant(), ZoneOffset.UTC))

    private fun trip(code: String, daysAhead: Long = 0, hour: Int = 17) =
        example.copy(shareCode = code, returnAlertAt = noon.withHour(hour).plusDays(daysAhead))

    @Test
    fun `looking at a later trip leaves the alarm of today alone`() {
        alarm.watch(trip("TODAY"))
        alarm.watch(trip("LATER", daysAhead = 2))
        assertEquals("TODAY", phone.ringsFor)
    }

    @Test
    fun `the trip of today takes the alarm from a later one`() {
        alarm.watch(trip("LATER", daysAhead = 2))
        alarm.watch(trip("TODAY"))
        assertEquals("TODAY", phone.ringsFor)
    }

    @Test
    fun `the server may move the time of the same trip either way`() {
        alarm.watch(trip("TODAY", hour = 17))
        alarm.watch(trip("TODAY", hour = 19))
        assertEquals(trip("TODAY", hour = 19).returnAlertAt.toInstant(), phone.waking?.at)
    }

    @Test
    fun `deleting another trip keeps the alarm, deleting its trip takes it away`() {
        alarm.watch(trip("TODAY"))
        alarm.forget("LATER")
        assertEquals("TODAY", phone.ringsFor)

        alarm.forget("TODAY")
        assertNull(phone.ringsFor)
        assertNull(phone.waking)
        assertEquals(listOf("LATER", "TODAY"), phone.dismissed)
    }

    @Test
    fun `an alarm left by an older app goes with the trip that is deleted`() {
        phone.ringsFor = "OLD" // set before anything was noted down
        alarm.forget("OLD")
        assertNull(phone.ringsFor)
    }

    @Test
    fun `a time gone by sets nothing`() {
        alarm.watch(trip("YESTERDAY", daysAhead = -1))
        assertNull(phone.ringsFor)
    }
}
