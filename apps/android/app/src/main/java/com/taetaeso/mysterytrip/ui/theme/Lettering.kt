package com.taetaeso.mysterytrip.ui.theme

import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import com.taetaeso.mysterytrip.R

private val Pretendard = FontFamily(
    Font(R.font.pretendard_regular, FontWeight.Normal),
    Font(R.font.pretendard_semibold, FontWeight.SemiBold),
    Font(R.font.pretendard_bold, FontWeight.Bold),
)

/** Text styles, named after what they are for. */
object Lettering {
    val placeName = style(26, FontWeight.Bold)
    val headline = style(21, FontWeight.Bold)

    /** Read at arm's length while walking. */
    val guide = style(26, FontWeight.Bold).copy(lineBreak = LineBreak.Heading)
    /** How far to the next thing to do, larger than anything else. */
    val distance = style(34, FontWeight.Bold)
    val keyword = style(17, FontWeight.SemiBold)
    val button = style(16, FontWeight.Bold)
    val cardTitle = style(15, FontWeight.SemiBold)
    val body = style(14, FontWeight.Normal)
    val note = style(13, FontWeight.Normal)
    val chip = style(12, FontWeight.SemiBold)

    private fun style(size: Int, weight: FontWeight) =
        TextStyle(fontFamily = Pretendard, fontSize = size.sp, fontWeight = weight, lineHeight = 1.5.em)
}
