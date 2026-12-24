package com.taetaeso.mysterytrip.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Destination
import com.taetaeso.mysterytrip.ui.theme.Night
import org.junit.Assert.assertTrue
import org.junit.Test

class PaletteTest {

    private fun contrast(a: Color, b: Color): Float {
        val (dark, light) = listOf(a.luminance(), b.luminance()).sorted()
        return (light + 0.05f) / (dark + 0.05f)
    }

    @Test
    fun `text that has to be read stands out from what is behind it`() {
        listOf(Night, Day).forEach { p ->
            val pairs = mapOf(
                "text on background" to (p.text to p.background),
                "text on card" to (p.text to p.card),
                "text on quiet" to (p.text to p.quiet),
                "soft text on background" to (p.textSoft to p.background),
                "soft text on card" to (p.textSoft to p.card),
                "soft text on quiet" to (p.textSoft to p.quiet),
                "warning on card" to (p.warning to p.card),
                "accent on background" to (p.accent to p.background),
                "text on accent" to (p.onAccent to p.accent),
                "text on point" to (p.onPoint to p.point),
                "text on secret" to (p.onSecret to p.secret),
                "number on the destination" to (Color.White to Destination),
            ) + p.sky.flatMapIndexed { at, sky ->
                listOf("text", "soft text", "accent", "warning").zip(listOf(p.text, p.textSoft, p.accent, p.warning)) { name, color -> "$name on sky $at" to (color to sky) }
            }
            pairs.forEach { (name, colors) ->
                val ratio = contrast(colors.first, colors.second)
                assertTrue("$name is $ratio (night: ${p.isNight})", ratio >= 4.5f)
            }
        }
    }
}
