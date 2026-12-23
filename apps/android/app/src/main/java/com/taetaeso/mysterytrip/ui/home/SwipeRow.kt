package com.taetaeso.mysterytrip.ui.home

import androidx.compose.animation.core.animate
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Lettering
import kotlin.math.roundToInt

/** Which row of a list shows its delete button: one at most. */
internal class OpenRow {
    var code by mutableStateOf<String?>(null)
}

/**
 * A row that slides to the left to show a delete button. Sliding deletes nothing: the button asks first.
 * A screen reader cannot slide, so it gets the same as an action of the row.
 *
 * @param onClick what tapping the row does while it is closed. Tapping an open row closes it
 */
@Composable
internal fun SwipeRow(
    code: String,
    open: OpenRow,
    onClick: () -> Unit,
    onDelete: () -> Unit,
    shape: Shape,
    background: Color,
    content: @Composable () -> Unit,
) {
    val delete = stringResource(R.string.home_delete)
    val reveal = 88.dp
    val width = with(LocalDensity.current) { reveal.toPx() }
    val isOpen = open.code == code
    var shift by remember { mutableFloatStateOf(0f) }
    var dragging by remember { mutableStateOf(false) }
    LaunchedEffect(isOpen, dragging) {
        if (!dragging) animate(shift, if (isOpen) -width else 0f) { value, _ -> shift = value }
    }
    val showing by remember { derivedStateOf { shift < 0f } }

    Box(Modifier.clipToBounds()) {
        if (showing) {
            Box(Modifier.matchParentSize(), contentAlignment = Alignment.CenterEnd) {
                Surface(
                    onClick = onDelete,
                    modifier = Modifier
                        .width(reveal)
                        .fillMaxHeight(),
                    shape = RoundedCornerShape(16.dp),
                    // The only red of the app's own colours.
                    color = Day.warning,
                    contentColor = Day.onAccent,
                ) {
                    Box(contentAlignment = Alignment.Center) { Text(delete, style = Lettering.cardTitle) }
                }
            }
        }
        Box(
            Modifier
                .offset { IntOffset(shift.roundToInt(), 0) }
                .draggable(
                    rememberDraggableState { shift = (shift + it).coerceIn(-width, 0f) },
                    Orientation.Horizontal,
                    onDragStarted = {
                        dragging = true
                        if (open.code != code) open.code = null
                    },
                    onDragStopped = { velocity ->
                        if (staysOpen(shift, velocity, width)) open.code = code else if (open.code == code) open.code = null
                        dragging = false
                    },
                )
                .clip(shape)
                .background(background)
                .clickable(role = Role.Button) { if (open.code == code) open.code = null else onClick() }
                .semantics {
                    customActions = listOf(
                        CustomAccessibilityAction(delete) {
                            onDelete()
                            true
                        },
                    )
                },
        ) { content() }
    }
}

/**
 * Whether a row let go of at [shift] stays open. A quick flick counts before the distance.
 *
 * @param shift how far the row is from closed, to the left below zero
 * @param velocity in pixels a second, to the left below zero
 * @param width of the delete button
 */
internal fun staysOpen(shift: Float, velocity: Float, width: Float): Boolean = when {
    velocity < -FLICK -> true
    velocity > FLICK -> false
    else -> shift < -width / 2
}

private const val FLICK = 800f
