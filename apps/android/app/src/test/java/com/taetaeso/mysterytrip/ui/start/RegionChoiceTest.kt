package com.taetaeso.mysterytrip.ui.start

import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.Contracts
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class RegionChoiceTest {

    @Test
    fun `regions are sorted into parts of the country`() {
        val areas = listOf("대전", "서울", "공주", "제천").byArea()

        assertEquals(listOf("서울"), areas[Area.SEOUL])
        assertEquals(listOf("대전", "공주"), areas[Area.CHUNGNAM])
        assertEquals(listOf("제천"), areas[Area.CHUNGBUK])
        assertEquals(emptyList<String>(), areas[Area.GANGWON])
    }

    @Test
    fun `every region of the team is in a part of the country and none of the parts is empty`() {
        val areas = Catalog.load(Contracts::config).regionNames.byArea()

        assertFalse(Area.OTHER in areas)
        assertEquals(emptyList<Area>(), areas.filterValues { it.isEmpty() }.keys.toList())
    }

    @Test
    fun `a region outside of them can still be chosen, below all the others`() {
        val areas = listOf("부산", "대전").byArea()

        assertEquals(Area.OTHER, areas.keys.last())
        assertEquals(listOf("부산"), areas[Area.OTHER])
        assertFalse(Area.OTHER in listOf("대전").byArea())
    }
}
