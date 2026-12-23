package com.taetaeso.mysterytrip.ui.map

import androidx.compose.animation.core.animate
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.input.pointer.util.addPointerInputChange
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Velocity

/**
 * How tall the map is, in dp. The bar below the map changes it.
 *
 * With [closes] the map can also be put away, to read what is below it on the whole screen. A page that is given
 * [scroll] then does so by itself: scrolled up it first takes the place of the map, pulled down from its top it
 * brings the map back. The screen around both needs [watchFinger].
 */
@Stable
class MapSize(start: Float, val closes: Boolean, private val density: Float) {

    var height by mutableFloatStateOf(start)
        private set

    /** As tall as the window allows. */
    var tallest by mutableFloatStateOf(SMALLEST)

    /** False while there is no map on the screen, so that nothing waits for it to close. */
    var onScreen by mutableStateOf(false)

    /** How fast the finger was when it let go, in dp a second. Down is more than zero. */
    var finger = 0f

    val closed: Boolean get() = height <= 0f
    val large: Boolean get() = height > (SMALLEST + tallest) / 2

    /** Goes up with each move, so that an earlier one still gliding lets go. */
    private var moves = 0

    /** Follows the finger. Says how far it went, down being more than zero. */
    fun pull(by: Float, most: Float = tallest): Float {
        moves++
        val before = height
        height = (before + by).coerceIn(if (closes) 0f else SMALLEST, maxOf(most, SMALLEST))
        return height - before
    }

    /** Where a map let go of at this height comes to rest. Too small to be of use, it either opens or closes. */
    fun rest(speed: Float): Float = when {
        height >= SMALLEST -> height
        speed < -FLICK -> 0f
        speed > FLICK || height > SMALLEST / 2 -> SMALLEST
        else -> 0f
    }

    /** The same for a flick of the page, which puts away a map of any height. Null when the page is to glide instead. */
    fun restOfPage(speed: Float): Float? = when {
        !closes || !onScreen || closed -> null
        speed < -FLICK -> 0f
        height < SMALLEST -> rest(speed)
        else -> null
    }

    suspend fun settle() = glide(rest(finger))

    /** Brings back a map that was put away, or was about to be. */
    suspend fun reopen() {
        if (height < SMALLEST) glide(SMALLEST)
    }

    suspend fun switch() = glide(if (closed || large) SMALLEST else tallest)

    private suspend fun glide(to: Float) {
        if (to == height) return
        val move = ++moves
        animate(height, to) { value, _ -> if (move == moves) height = value }
    }

    val scroll = object : NestedScrollConnection {
        override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset =
            if (mine(source) && available.y < 0 && !closed) Offset(0f, pull(available.y / density) * density) else Offset.Zero

        override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset =
            if (mine(source) && available.y > 0 && height < SMALLEST) Offset(0f, pull(available.y / density, SMALLEST) * density)
            else Offset.Zero

        override suspend fun onPreFling(available: Velocity): Velocity {
            glide(restOfPage(finger) ?: return Velocity.Zero)
            return available
        }

        private fun mine(source: NestedScrollSource) = closes && onScreen && source == NestedScrollSource.UserInput
    }

    companion object {
        const val SMALLEST = 220f

        /** In dp a second. Faster than this, the direction counts and not the place. */
        private const val FLICK = 300f
    }
}

/**
 * Tells [size] how fast the finger lets go. The bar and the page cannot tell: they move along with the finger, so to
 * them it seems to stand still. For something that stays where it is and has both inside.
 */
fun Modifier.watchFinger(size: MapSize): Modifier = pointerInput(size) {
    awaitEachGesture {
        val tracker = VelocityTracker()
        val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
        tracker.addPointerInputChange(down)
        // On the way in, so that it is known before the bar or the page hears that the finger is gone.
        do {
            val change = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull { it.id == down.id } ?: break
            tracker.addPointerInputChange(change)
            if (!change.pressed) size.finger = tracker.calculateVelocity().y.toDp().value
        } while (change.pressed)
    }
}

@Composable
fun rememberMapSize(closes: Boolean = false): MapSize {
    val density = LocalDensity.current.density
    val saver = Saver<MapSize, Float>({ it.height }, { MapSize(it, closes, density) })
    return rememberSaveable(closes, density, saver = saver) { MapSize(MapSize.SMALLEST, closes, density) }
}
