package com.taetaeso.mysterytrip.ui.courses

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

private const val BETWEEN_HATS = 120f
private const val FRONT = 90f
private const val HAT_SHAPE = 1.05f

/** Which hat is in front, and the trick of the one being opened. */
@Stable
class HatTableState(front: Int) {
    var front by mutableIntStateOf(front)
        private set
    var busy by mutableStateOf(false)
        private set

    private val turn = Animatable(0f)
    private val flip = Animatable(0f)
    private val tilt = Animatable(0f)
    private val glow = Animatable(0f)

    /** Degrees around the table, [FRONT] being closest to the traveller. */
    fun angleOf(hat: Int): Float = FRONT + (front - hat) * BETWEEN_HATS + turn.value
    fun flipOf(hat: Int): Float = if (hat == front) flip.value else 0f
    fun tiltOf(hat: Int): Float = if (hat == front) tilt.value else 0f
    fun glowOf(hat: Int): Float = if (hat == front) glow.value else 0f

    /** Brings the hat to the front, shakes it, turns it over and lets the light out. */
    suspend fun open(hat: Int) = doing {
        flip.snapTo(0f)
        glow.snapTo(0f)
        if (hat != front) {
            turn.animateTo(shortestWay(hat - front) * BETWEEN_HATS, tween(650, easing = FastOutSlowInEasing))
            front = hat
            turn.snapTo(0f)
        }
        tilt.animateTo(
            0f,
            keyframes {
                durationMillis = 420
                -9f at 80
                8f at 180
                -6f at 280
                3f at 360
            },
        )
        flip.animateTo(1f, tween(480, easing = FastOutSlowInEasing))
        glow.animateTo(1f, tween(380))
    }

    /** Puts the open hat back the way it was. */
    suspend fun close() = doing {
        glow.animateTo(0f, tween(160))
        flip.animateTo(0f, tween(360, easing = FastOutSlowInEasing))
    }

    private suspend fun doing(trick: suspend () -> Unit) {
        busy = true
        try {
            trick()
        } finally {
            busy = false
        }
    }

    /** Two hats to one side is the same as one to the other. */
    private fun shortestWay(steps: Int): Int = when (steps) {
        2 -> -1
        -2 -> 1
        else -> steps
    }

    companion object {
        val Saver = Saver<HatTableState, Int>({ it.front }, { HatTableState(it) })
    }
}

/** The middle hat starts in front. A new [offer] starts over. */
@Composable
fun rememberHatTableState(offer: Any, count: Int): HatTableState =
    rememberSaveable(offer, saver = HatTableState.Saver) { HatTableState(front = (count - 1).coerceIn(0, 1)) }

/**
 * @param label what stands under the hat
 * @param spoken what a screen reader says for it
 */
data class HatFace(val label: String, val spoken: String, val seen: Boolean)

@Composable
fun HatTable(state: HatTableState, hats: List<HatFace>, onOpened: (Int) -> Unit, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    val colors = SecretTheme.colors
    Table(hats.size, state::angleOf, modifier) { index ->
        val hat = hats[index]
        val open: () -> Unit = {
            if (!state.busy) {
                scope.launch {
                    state.open(index)
                    onOpened(index)
                }
            }
        }
        Column(
            Modifier
                .clickable(interactionSource = null, indication = null, onClick = open)
                .clearAndSetSemantics {
                    contentDescription = hat.spoken
                    role = Role.Button
                    onClick {
                        open()
                        true
                    }
                },
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Canvas(
                Modifier
                    .fillMaxWidth()
                    .aspectRatio(HAT_SHAPE),
            ) { drawHat(state.flipOf(index), state.tiltOf(index), state.glowOf(index)) }
            Text(hat.label, style = Lettering.button, color = if (hat.seen) colors.accent else colors.text)
        }
    }
}

/** Three hats going round and round, for as long as there is nothing to choose from. */
@Composable
fun ShufflingHats(modifier: Modifier = Modifier) {
    val turn = rememberInfiniteTransition(label = "shuffle").animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(4_500, easing = LinearEasing)),
        label = "turn",
    )
    Table(count = 3, angleOf = { FRONT + it * BETWEEN_HATS + turn.value }, modifier.clearAndSetSemantics {}) {
        Canvas(
            Modifier
                .fillMaxWidth()
                .aspectRatio(HAT_SHAPE),
        ) { drawHat() }
    }
}

/** A round table seen from the side. Things further back are smaller and behind the others. */
@Composable
private fun Table(count: Int, angleOf: (Int) -> Float, modifier: Modifier, item: @Composable (Int) -> Unit) {
    val windowHeight = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() }
    BoxWithConstraints(modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
        val width = min(min(maxWidth, 440.dp), windowHeight * 0.6f)
        Box(Modifier.size(width, width * 0.84f)) {
            TableTop(Modifier.matchParentSize())
            Layout(content = { repeat(count) { Box { item(it) } } }, Modifier.matchParentSize()) { items, constraints ->
                val whole = constraints.maxWidth
                val hatWidth = (whole * 0.38f).roundToInt()
                val hatHeight = hatWidth / HAT_SHAPE
                val placeables = items.map { it.measure(Constraints.fixedWidth(hatWidth)) }
                layout(whole, constraints.maxHeight) {
                    placeables.forEachIndexed { index, placeable ->
                        val radians = angleOf(index) / 180 * PI
                        val nearness = (sin(radians).toFloat() + 1) / 2 // 0 at the back, 1 in front
                        val foot = whole * (0.48f + 0.24f * sin(radians).toFloat())
                        placeable.placeWithLayer(
                            x = (whole * (0.5f + 0.32f * cos(radians).toFloat()) - hatWidth / 2f).roundToInt(),
                            y = (foot - hatHeight).roundToInt(),
                            zIndex = nearness,
                        ) {
                            scaleX = 0.66f + 0.34f * nearness
                            scaleY = scaleX
                            transformOrigin = TransformOrigin(0.5f, hatHeight / placeable.height)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TableTop(modifier: Modifier) {
    val colors = SecretTheme.colors
    Canvas(modifier) {
        val centre = Offset(size.width / 2, size.width * 0.5f)
        val radius = Offset(size.width * 0.46f, size.width * 0.3f)
        drawOval(
            Brush.radialGradient(listOf(colors.quiet, colors.card), centre, radius.x),
            centre - radius,
            Size(radius.x * 2, radius.y * 2),
        )
        val inner = radius * 0.84f
        drawOval(
            colors.line,
            centre - inner,
            Size(inner.x * 2, inner.y * 2),
            style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 5.dp.toPx()))),
        )
    }
}
