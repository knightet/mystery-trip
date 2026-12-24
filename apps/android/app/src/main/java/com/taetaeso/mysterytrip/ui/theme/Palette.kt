package com.taetaeso.mysterytrip.ui.theme

import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color

private val Navy = Color(0xFF1B1C37)
private val Purple = Color(0xFF873687)
private val Pink = Color(0xFFD89DC5)
private val Mint = Color(0xFF8CE2CE)

/** The traveller on the map, by night and by day. Nothing else is blue. */
val WhereIAm = Color(0xFF2F7BFF)

/** Where the way leads, on the map. Nothing else there is red. */
val Destination = Color(0xFFD32F2F)

/** Behind white words on a photo. The photo still shows through; any lighter and small words get lost on a white one. */
val PhotoShade = Color(0x80000000)

/** Every colour a screen may use. Screens never write a colour value themselves. */
@Immutable
data class Palette(
    val isNight: Boolean,
    val background: Color,
    val card: Color,
    val line: Color,
    val text: Color,
    val textSoft: Color,
    /** For switched-off things only: too faint for text that has to be read. */
    val textOff: Color,
    val accent: Color,
    val accentSoft: Color,
    val onAccent: Color,
    val quiet: Color,
    val warning: Color,
    val secret: Color = Purple,
    val onSecret: Color = Color.White,
    /** The next thing to press, how far we are and what is chosen. For nothing else, or it stops standing out. */
    val point: Color = Mint,
    val onPoint: Color = Navy,
    /** What a screen lies on, from top to bottom. */
    val sky: List<Color> = listOf(background, background),
)

/** Until the traveller arrives, everything is a secret. The sky has the last of the evening light in it. */
val Night = Palette(
    isNight = true,
    background = Navy,
    card = Color(0xFF28234A),
    line = Color(0xFF4B4270),
    text = Color.White,
    textSoft = Color(0xFFB4B4C4),
    textOff = Color(0xFF8385A0),
    accent = Pink,
    accentSoft = Color(0xFF43305A),
    onAccent = Navy,
    quiet = Color(0xFF382F5E),
    warning = Color(0xFFF0B67F),
    sky = listOf(Color(0xFF15162C), Color(0xFF211B3B), Color(0xFF3E2749)),
)

/** After arriving, once the place is out in the open. */
val Day = Palette(
    isNight = false,
    background = Color.White,
    card = Color.White,
    line = Color(0xFFE6E2E8),
    text = Navy,
    textSoft = Color(0xFF62606F),
    textOff = Color(0xFF9A98A8),
    accent = Purple,
    accentSoft = Color(0xFFF3EAF2),
    onAccent = Color.White,
    quiet = Color(0xFFF2F0F5),
    warning = Color(0xFFB42318),
)

/** The magician's hat is black with a pink band, whatever the palette around it. */
object HatColors {
    val felt = Color(0xFF10111E)
    val feltShade = Color(0xFF05060D)
    val feltShine = Color(0xFF4A4C66)
    val hole = Color(0xFF020207)
    val edge = Pink
    val bandLight = Pink
    val bandDark = Purple
    val sparkle = Color.White
}
