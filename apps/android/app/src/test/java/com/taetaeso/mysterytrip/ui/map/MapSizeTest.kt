package com.taetaeso.mysterytrip.ui.map

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollSource.Companion.SideEffect
import androidx.compose.ui.input.nestedscroll.NestedScrollSource.Companion.UserInput
import com.taetaeso.mysterytrip.ui.map.MapSize.Companion.SMALLEST
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MapSizeTest {

    private fun map(closes: Boolean = true) = MapSize(SMALLEST, closes, density = 2f).apply {
        tallest = 500f
        onScreen = true
    }

    private fun MapSize.up(by: Float) = scroll.onPreScroll(Offset(0f, -by), UserInput).y
    private fun MapSize.down(by: Float) = scroll.onPostScroll(Offset.Zero, Offset(0f, by), UserInput).y

    @Test
    fun `the bar puts the map away and brings it back`() {
        val map = map()
        map.pull(-1000f)
        assertTrue(map.closed)
        map.pull(1000f)
        assertEquals(500f, map.height)
    }

    @Test
    fun `where it cannot close it stays large enough to read`() {
        val map = map(closes = false)
        map.pull(-1000f)
        assertEquals(SMALLEST, map.height)
        assertEquals("the page scrolls as usual", 0f, map.up(100f))
    }

    @Test
    fun `the page takes the place of the map before it scrolls`() {
        val map = map()
        assertEquals("pixels, two for each dp", -100f, map.up(100f))
        assertEquals(SMALLEST - 50, map.height)
        assertEquals("only what was left of the map", -340f, map.up(1000f))
        assertTrue(map.closed)
        assertEquals("now the page scrolls", 0f, map.up(100f))
    }

    @Test
    fun `pulled down from its top the page brings the map back, but no larger than it was`() {
        val map = map()
        map.up(1000f)
        assertEquals(440f, map.down(2000f))
        assertEquals(SMALLEST, map.height)
        assertEquals(0f, map.down(100f))
    }

    @Test
    fun `a page that glides to its top leaves the map away`() {
        val map = map()
        map.up(1000f)
        assertEquals(Offset.Zero, map.scroll.onPostScroll(Offset.Zero, Offset(0f, 100f), SideEffect))
        assertTrue(map.closed)
    }

    @Test
    fun `without a map the page scrolls at once`() {
        val map = map().apply { onScreen = false }
        assertEquals(0f, map.up(100f))
        assertFalse(map.closed)
    }

    @Test
    fun `let go halfway it opens or closes`() {
        val map = map()
        map.pull(-90f)
        assertEquals("more than half", SMALLEST, map.rest(0f))
        assertEquals("flicked up", 0f, map.rest(-1000f))
        map.pull(-90f)
        assertEquals("less than half", 0f, map.rest(0f))
        assertEquals("flicked down", SMALLEST, map.rest(1000f))
        map.pull(200f)
        assertEquals("large enough to stay as it is", 240f, map.rest(-1000f))
    }

    @Test
    fun `a flick of the page puts away a map of any height`() {
        val map = map()
        map.pull(150f)
        assertEquals(0f, map.restOfPage(-1000f))
        assertNull("let go without a flick the page just stops", map.restOfPage(0f))
        map.pull(-1000f)
        assertNull("no map left, so the page glides", map.restOfPage(-1000f))
    }
}
