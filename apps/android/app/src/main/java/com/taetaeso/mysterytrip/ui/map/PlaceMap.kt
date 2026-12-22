package com.taetaeso.mysterytrip.ui.map

import androidx.compose.animation.core.animate
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * The revealed places on a Kakao map, joined in the order they were visited, and the way to the next one.
 * Nothing at all while there is nothing to show, or when the window is too low for a map and text.
 * @param here where the phone is, as a dot. The map does not move along with it
 * @param shopNames whether the map may name shops and sights. Not while the end of the way is still a secret
 *
 * Do not lay anything over its lower edge: the Kakao logo has to stay visible.
 */
@Composable
fun PlaceMap(
    pins: List<Pin>,
    modifier: Modifier = Modifier,
    lines: Lines = pins.lines(),
    shopNames: Boolean = true,
    here: Position? = null,
) {
    val window = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() }
    if (pins.isEmpty() && lines.ahead.isEmpty() || window < 480.dp) return

    val hasMap = mysteryTripApp().hasMap
    var broken by remember { mutableStateOf(false) }
    // Leaves room for the headline and the buttons.
    val tallest = (window - 340.dp).coerceAtLeast(Smallest)
    var wanted by rememberSaveable { mutableFloatStateOf(Smallest.value) }
    val height = wanted.dp.coerceIn(Smallest, tallest)
    val frame = modifier
        .fillMaxWidth()
        .height(if (hasMap && !broken) height else Smallest)
        .background(SecretTheme.colors.quiet)

    if (hasMap && !broken) {
        val names = pins.joinToString { "${it.seq} ${it.name}" }
        val description = if (pins.isEmpty()) stringResource(R.string.map_way_only) else stringResource(R.string.map_places, names)
        Box(frame.semantics { contentDescription = description }) {
            KakaoMapView(pins, lines, shopNames, here, onBroken = { broken = true }, Modifier.fillMaxSize())
        }
        if (tallest > Smallest) {
            MapHandle(
                large = height > (Smallest + tallest) / 2,
                onPull = { wanted = (height + it).coerceIn(Smallest, tallest).value },
                onSwitch = { large -> animate(height.value, (if (large) tallest else Smallest).value) { value, _ -> wanted = value } },
            )
        }
        val note = when {
            lines.ahead.isNotEmpty() -> stringResource(R.string.map_route)
            lines.dotted != null -> stringResource(R.string.map_way)
            lines.order.isNotEmpty() -> stringResource(R.string.map_order)
            else -> null
        }
        if (note != null) {
            Text(
                note,
                Modifier.padding(horizontal = 18.dp),
                style = Lettering.note,
                color = SecretTheme.colors.textSoft,
            )
        }
    } else {
        Column(
            frame.padding(18.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                stringResource(R.string.map_failed),
                style = Lettering.note,
                color = SecretTheme.colors.textSoft,
                textAlign = TextAlign.Center,
            )
            if (hasMap) {
                TextButton({ broken = false }) { Text(stringResource(R.string.try_again), style = Lettering.cardTitle) }
            }
        }
    }
}

private val Smallest = 220.dp

/**
 * The bar between the map and what is below it. Pulling it changes the size of the map, a tap makes it large or small.
 *
 * @param onPull how far it was pulled down
 * @param onSwitch gets whether the map is to be large
 */
@Composable
private fun MapHandle(large: Boolean, onPull: (Dp) -> Unit, onSwitch: suspend (Boolean) -> Unit) {
    val density = LocalDensity.current
    val scope = rememberCoroutineScope()
    var switching by remember { mutableStateOf<Job?>(null) }
    val name = stringResource(R.string.map_size)
    Box(
        Modifier
            .fillMaxWidth()
            .height(36.dp)
            .draggable(
                rememberDraggableState { onPull(with(density) { it.toDp() }) },
                Orientation.Vertical,
                onDragStarted = { switching?.cancel() },
            )
            .clickable(
                interactionSource = null,
                indication = null,
                onClickLabel = stringResource(if (large) R.string.map_smaller else R.string.map_larger),
                role = Role.Button,
            ) {
                switching?.cancel()
                switching = scope.launch { onSwitch(!large) }
            }
            .semantics { contentDescription = name },
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier
                .size(width = 44.dp, height = 5.dp)
                .background(SecretTheme.colors.textOff, CircleShape),
        )
    }
}
