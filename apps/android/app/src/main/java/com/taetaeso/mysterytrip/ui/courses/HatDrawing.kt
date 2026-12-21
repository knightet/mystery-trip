package com.taetaeso.mysterytrip.ui.courses

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import com.taetaeso.mysterytrip.ui.theme.HatColors
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin

// The hat is described with its brim one unit wide, standing on (0, 0), up being negative.
// "Upright" is the way it is worn; turned over, the opening is on top.

private const val MIDDLE = -0.43f

private val Brim = Path().apply {
    moveTo(-0.5f, -0.22f)
    cubicTo(-0.5f, -0.30f, -0.41f, -0.31f, -0.34f, -0.23f)
    cubicTo(-0.30f, -0.18f, -0.28f, -0.16f, -0.25f, -0.15f)
    lineTo(0.25f, -0.15f)
    cubicTo(0.28f, -0.16f, 0.30f, -0.18f, 0.34f, -0.23f)
    cubicTo(0.41f, -0.31f, 0.5f, -0.30f, 0.5f, -0.22f)
    cubicTo(0.43f, -0.05f, 0.2f, 0f, 0f, 0f)
    cubicTo(-0.2f, 0f, -0.43f, -0.05f, -0.5f, -0.22f)
    close()
}

private val Crown = Path().apply {
    moveTo(-0.31f, -0.80f)
    cubicTo(-0.275f, -0.60f, -0.26f, -0.40f, -0.255f, -0.15f)
    quadraticTo(0f, -0.05f, 0.255f, -0.15f)
    cubicTo(0.26f, -0.40f, 0.275f, -0.60f, 0.31f, -0.80f)
    close()
}
private val CrownTop = Rect(-0.31f, -0.865f, 0.31f, -0.735f)

private val Band = Path().apply {
    moveTo(-0.262f, -0.33f)
    quadraticTo(0f, -0.23f, 0.262f, -0.33f)
    lineTo(0.255f, -0.15f)
    quadraticTo(0f, -0.05f, -0.255f, -0.15f)
    close()
}

private val CrownBelow = Path().apply {
    moveTo(-0.25f, -0.70f)
    cubicTo(-0.255f, -0.45f, -0.275f, -0.25f, -0.31f, -0.06f)
    quadraticTo(0f, 0.05f, 0.31f, -0.06f)
    cubicTo(0.275f, -0.25f, 0.255f, -0.45f, 0.25f, -0.70f)
    close()
}
private val BandBelow = Path().apply {
    moveTo(-0.25f, -0.66f)
    lineTo(-0.257f, -0.45f)
    quadraticTo(0f, -0.36f, 0.257f, -0.45f)
    lineTo(0.25f, -0.66f)
    close()
}
private val BrimAbove = Path().apply {
    moveTo(-0.5f, -0.76f)
    cubicTo(-0.48f, -0.90f, -0.25f, -0.86f, 0f, -0.86f)
    cubicTo(0.25f, -0.86f, 0.48f, -0.90f, 0.5f, -0.76f)
    cubicTo(0.45f, -0.62f, 0.22f, -0.59f, 0f, -0.59f)
    cubicTo(-0.22f, -0.59f, -0.45f, -0.62f, -0.5f, -0.76f)
    close()
}
private val Hole = Rect(-0.27f, -0.81f, 0.27f, -0.67f)

private val Felt = Brush.horizontalGradient(
    0f to HatColors.felt,
    0.2f to HatColors.feltShine,
    0.5f to HatColors.felt,
    1f to HatColors.feltShade,
    startX = -0.32f,
    endX = 0.32f,
)
private val BrimFelt = Brush.horizontalGradient(
    0f to HatColors.feltShade,
    0.22f to HatColors.feltShine,
    0.5f to HatColors.felt,
    1f to HatColors.feltShade,
    startX = -0.5f,
    endX = 0.5f,
)
private val Ribbon = Brush.horizontalGradient(
    0f to HatColors.bandDark,
    0.35f to HatColors.bandLight,
    1f to HatColors.bandDark,
    startX = -0.26f,
    endX = 0.26f,
)

/**
 * Draws the hat as wide as the canvas, standing on its bottom edge.
 *
 * @param flip 0 upright, 1 turned over; in between it leaves the table
 * @param tilt degrees it leans to the side
 * @param glow 0 nothing, 1 light and sparkles come out of the opening
 */
fun DrawScope.drawHat(flip: Float = 0f, tilt: Float = 0f, glow: Float = 0f) {
    val unit = size.width * 0.94f
    val lift = sin(flip * PI).toFloat() * 0.3f
    withTransform({
        translate(size.width / 2, size.height - unit * 0.05f)
        scale(unit, unit, Offset.Zero)
    }) {
        val shadow = 1f - lift
        drawOval(
            Color.Black.copy(alpha = 0.35f * shadow),
            Offset(-0.42f * shadow, -0.07f),
            Size(0.84f * shadow, 0.12f),
        )
        withTransform({
            translate(0f, -lift)
            rotate(tilt, Offset.Zero)
            // Seen from the side, turning over looks like getting flat and tall again.
            scale(1f, abs(cos(flip * PI)).toFloat().coerceAtLeast(0.05f), Offset(0f, MIDDLE))
        }) {
            if (flip < 0.5f) drawUpright() else drawTurnedOver(glow)
        }
    }
}

private fun DrawScope.drawUpright() {
    val edge = Stroke(0.012f)
    drawPath(Brim, BrimFelt)
    drawPath(Brim, HatColors.edge, style = edge)
    drawPath(Crown, Felt)
    drawPath(Band, Ribbon)
    drawOval(HatColors.felt, CrownTop.topLeft, CrownTop.size)
    drawOval(HatColors.edge, CrownTop.topLeft, CrownTop.size, style = edge)
}

private fun DrawScope.drawTurnedOver(glow: Float) {
    drawPath(CrownBelow, Felt)
    drawPath(BandBelow, Ribbon)
    drawPath(BrimAbove, BrimFelt)
    drawPath(BrimAbove, HatColors.edge, style = Stroke(0.012f))
    drawOval(HatColors.hole, Hole.topLeft, Hole.size)
    drawOval(HatColors.bandDark, Hole.topLeft, Hole.size, style = Stroke(0.02f))
    if (glow > 0f) drawMagic(glow)
}

private const val SPARKLES = 16

private fun DrawScope.drawMagic(glow: Float) {
    val top = Hole.center.y - 0.75f * glow
    val light = Path().apply {
        moveTo(Hole.left, Hole.center.y)
        quadraticTo(0f, Hole.bottom + 0.05f, Hole.right, Hole.center.y)
        lineTo(0.5f, top)
        lineTo(-0.5f, top)
        close()
    }
    drawPath(
        light,
        Brush.verticalGradient(
            listOf(Color.Transparent, HatColors.bandLight.copy(alpha = 0.55f * glow)),
            startY = top,
            endY = Hole.bottom,
        ),
    )
    repeat(SPARKLES) { i ->
        // Spread over the light without looking lined up; the same every time.
        val rise = (i * 0.5698f) % 1f * glow
        val side = (i * 0.7549f) % 1f * 2 - 1
        val centre = Offset(side * (0.2f + 0.25f * rise), Hole.center.y - 0.68f * rise)
        val half = 0.012f + 0.014f * ((i * 0.27f) % 1f)
        val diamond = Path().apply {
            moveTo(centre.x, centre.y - half * 1.5f)
            lineTo(centre.x + half, centre.y)
            lineTo(centre.x, centre.y + half * 1.5f)
            lineTo(centre.x - half, centre.y)
            close()
        }
        drawPath(diamond, if (i % 2 == 0) HatColors.sparkle else HatColors.edge, alpha = glow * (1f - 0.6f * rise))
    }
}
