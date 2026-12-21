package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.Night

/**
 * Covers the place just arrived at with the night, then breaks the seal and pulls both halves away.
 * A tap skips it, and with animations switched off on the phone it is over at once.
 */
@Composable
fun OpeningSeal(onOpened: () -> Unit) {
    val shake = remember { Animatable(0f) }
    val open = remember { Animatable(0f) }

    LaunchedEffect(Unit) {
        shake.animateTo(
            0f,
            keyframes {
                durationMillis = 700
                -8f at 120
                9f at 260
                -11f at 400
                11f at 520
                -6f at 620
            },
        )
        open.animateTo(1f, tween(650, easing = FastOutSlowInEasing))
        onOpened()
    }

    Box(
        Modifier
            .fillMaxSize()
            .clickable(interactionSource = null, indication = null, onClick = onOpened)
            .clearAndSetSemantics {},
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.fillMaxSize()) {
            val half = size.height / 2
            val line = 4.dp.toPx()
            translate(top = -half * open.value) {
                clipRect(bottom = half) {
                    drawCurtain()
                    drawRect(Night.accent, Offset(0f, half - line), Size(size.width, line))
                }
            }
            translate(top = half * open.value) {
                clipRect(top = half) { drawCurtain() }
            }
        }
        Box(
            Modifier
                .graphicsLayer {
                    rotationZ = shake.value
                    scaleX = 1f + open.value
                    scaleY = scaleX
                    alpha = (1f - 2 * open.value).coerceAtLeast(0f)
                }
                .size(112.dp)
                .background(Night.secret, RoundedCornerShape(18.dp))
                .border(2.dp, Night.accent, RoundedCornerShape(18.dp)),
            contentAlignment = Alignment.Center,
        ) { Text("?", style = Lettering.placeName, color = Night.onSecret) }
    }
}

private fun DrawScope.drawCurtain() {
    drawRect(Night.background)
    val stripe = 22.dp.toPx()
    var x = -size.height
    while (x < size.width) {
        drawLine(Night.card, Offset(x, size.height), Offset(x + size.height, 0f), strokeWidth = stripe / 2)
        x += stripe * 2
    }
}
