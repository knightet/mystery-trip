package com.taetaeso.mysterytrip.ui.map

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Run this on a real phone to see whether the map works: the examples of the contract have no positions yet.
 * The points are made up and stand for no place.
 */
@Preview
@Composable
fun MapWithPins() {
    val pins = listOf(
        Pin(1, "A", 36.330, 127.430, visited = true),
        Pin(2, "B", 36.336, 127.424, visited = false),
        Pin(3, "C", 36.338, 127.436, visited = true),
    )
    SecretTheme(Night) {
        ScreenFrame(headline = "Map", top = { PlaceMap(pins, lines = pins.lines().copy(dotted = Way(36.338, 127.436, 36.331, 127.442)), shopNames = false) }, buttons = {}) { Text("1 and 3 are joined by dots, 2 is grey, dots lead away from 3") }
    }
}
