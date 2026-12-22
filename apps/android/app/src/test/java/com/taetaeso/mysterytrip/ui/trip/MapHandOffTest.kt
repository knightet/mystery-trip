package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MapHandOffTest {

    private val open = ContractJson.decodeFromString<TripPublic>(Contracts.example("trip_public"))
        .steps.filterIsInstance<TripStep.Open>().first().copy(lat = 36.22395, lng = 127.91535, name = "인터 식당")
    private val route = ContractJson.decodeFromString<StepRoute>(Contracts.example("step_route"))

    private fun destination(step: TripStep.Open = open, way: StepRoute? = route) = step.destination(way, "다음 장소")

    @Test
    fun `Naver gets the place and starts from where the phone is`() {
        val link = MapApp.NAVER.link(destination()!!)
        assertEquals(
            "nmap://route/public?dlat=36.22395&dlng=127.91535" +
                "&dname=%EC%9D%B8%ED%84%B0%20%EC%8B%9D%EB%8B%B9&appname=com.taetaeso.mysterytrip",
            link,
        )
        assertFalse("slat" in link)
    }

    @Test
    fun `Google gets the place and starts from where the phone is`() {
        val link = MapApp.GOOGLE.link(destination()!!)
        assertEquals("https://www.google.com/maps/dir/?api=1&destination=36.22395%2C127.91535&travelmode=transit", link)
        assertFalse("origin" in link)
    }

    @Test
    fun `a way that is only walked is asked for on foot`() {
        val walk = route.copy(legs = route.legs.filter { it.mode == RouteMode.WALK })
        assertTrue(MapApp.NAVER.link(destination(way = walk)!!).startsWith("nmap://route/walk?"))
        assertFalse(destination(way = null)!!.onFoot)
    }

    @Test
    fun `for a walk Naver comes first, otherwise the app on the phone`() {
        val onlyGoogle = { app: MapApp -> app == MapApp.GOOGLE }
        val ride = destination()!!.copy(onFoot = false)
        assertEquals(listOf(MapApp.GOOGLE, MapApp.NAVER), mapAppsFor(ride, onlyGoogle))
        assertEquals(listOf(MapApp.NAVER, MapApp.GOOGLE), mapAppsFor(ride) { true })
        assertEquals(listOf(MapApp.NAVER, MapApp.GOOGLE), mapAppsFor(ride.copy(onFoot = true), onlyGoogle))
    }

    @Test
    fun `a secret name is not handed over`() {
        assertEquals("다음 장소", destination(open.copy(name = null))!!.label)
    }

    @Test
    fun `no position, no button`() {
        assertNull(destination(open.copy(lat = null)))
    }
}
