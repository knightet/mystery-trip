package com.taetaeso.mysterytrip.ui.start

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
    fun `a region outside of them can still be chosen, below all the others`() {
        val areas = listOf("안동", "대전").byArea()

        assertEquals(Area.OTHER, areas.keys.last())
        assertEquals(listOf("안동"), areas[Area.OTHER])
        assertFalse(Area.OTHER in listOf("대전").byArea())
    }
}
