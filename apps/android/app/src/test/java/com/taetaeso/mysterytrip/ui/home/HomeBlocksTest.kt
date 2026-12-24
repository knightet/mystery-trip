package com.taetaeso.mysterytrip.ui.home

import com.taetaeso.mysterytrip.data.TripDiary.OpenTrip
import org.junit.Assert.assertEquals
import org.junit.Test

class HomeBlocksTest {

    @Test
    fun `a new trip comes first, then the two groups without a trip`() {
        assertEquals(
            listOf(HomeBlock.Start, HomeBlock.NothingToday, HomeBlock.Planned(0)),
            homeBlocks(goingOn = emptyList(), planned = 0),
        )
    }

    @Test
    fun `every trip to go on with is on the home screen, the later ones are counted`() {
        val trips = listOf(OpenTrip("A"), OpenTrip("B"))

        assertEquals(
            listOf(HomeBlock.Start, HomeBlock.GoingOn(trips), HomeBlock.Planned(3)),
            homeBlocks(goingOn = trips, planned = 3),
        )
    }
}
