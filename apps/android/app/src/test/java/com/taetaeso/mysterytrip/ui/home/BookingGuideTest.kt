package com.taetaeso.mysterytrip.ui.home

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.URI

class BookingGuideTest {

    private val sites = TicketKinds.flatMap { it.sites }

    @Test
    fun `every site is a secure address of its own`() {
        sites.forEach { assertTrue(it.address, URI(it.address).scheme == "https" && URI(it.address).host != null) }
        assertEquals(sites.size, sites.map { it.address }.toSet().size)
    }

    @Test
    fun `trains and intercity buses say where to book them`() {
        assertTrue(TicketKinds.count { it.sites.isNotEmpty() } >= 3)
    }
}
