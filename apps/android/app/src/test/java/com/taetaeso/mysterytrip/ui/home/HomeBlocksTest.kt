package com.taetaeso.mysterytrip.ui.home

import com.taetaeso.mysterytrip.data.TripDiary.OpenTrip
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate

class HomeBlocksTest {

    private val today = LocalDate.of(2026, 12, 23)
    private val now = OpenTrip("TODAY", date = "2026-12-23")
    private val later = OpenTrip("LATER", date = "2026-12-24")
    private val days = mapOf(today.plusDays(1) to listOf(later))

    @Test
    fun `without a trip both groups are there and say so`() {
        assertEquals(
            listOf(HomeBlock.NothingToday, HomeBlock.Start, HomeBlock.NothingPlanned),
            homeBlocks(emptyList(), emptyMap()),
        )
    }

    @Test
    fun `with only a trip of today nothing is planned`() {
        assertEquals(
            listOf(HomeBlock.GoingOn(listOf(now)), HomeBlock.Start, HomeBlock.NothingPlanned),
            homeBlocks(listOf(now), emptyMap()),
        )
    }

    @Test
    fun `with only planned trips nothing leaves today`() {
        assertEquals(
            listOf(HomeBlock.NothingToday, HomeBlock.Start, HomeBlock.Planned(days)),
            homeBlocks(emptyList(), days),
        )
    }
}
