package com.taetaeso.mysterytrip.ui.home

import org.junit.Assert.assertEquals
import org.junit.Test

class HomeBlocksTest {

    @Test
    fun `both lists are offered without a trip, then a new one`() {
        assertEquals(
            listOf(HomeBlock.GoingOn(0), HomeBlock.Planned(0), HomeBlock.Start),
            homeBlocks(goingOn = 0, planned = 0),
        )
    }

    @Test
    fun `each list says how many trips it has`() {
        assertEquals(
            listOf(HomeBlock.GoingOn(1), HomeBlock.Planned(3), HomeBlock.Start),
            homeBlocks(goingOn = 1, planned = 3),
        )
    }
}
