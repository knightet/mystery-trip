package com.taetaeso.mysterytrip.ui.home

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SwipeRowTest {

    @Test
    fun `a slow drag opens past half of the button`() {
        assertFalse(staysOpen(shift = -40f, velocity = 0f, width = 100f))
        assertTrue(staysOpen(shift = -60f, velocity = 0f, width = 100f))
    }

    @Test
    fun `a flick decides before the distance`() {
        assertTrue(staysOpen(shift = -10f, velocity = -2000f, width = 100f))
        assertFalse(staysOpen(shift = -90f, velocity = 2000f, width = 100f))
    }
}
