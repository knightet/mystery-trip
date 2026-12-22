package com.taetaeso.mysterytrip.ui.map

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.launch

/**
 * The revealed places on a Kakao map, joined in the order they were visited, and the way to the next one.
 * Nothing at all while there is nothing to show, or when the window is too low for a map and text.
 * @param here where the phone is, as a dot. The map does not move along with it
 * @param shopNames whether the map may name shops and sights. Not while the end of the way is still a secret
 *
 * Do not lay anything over its lower edge: the Kakao logo has to stay visible. For that reason a map that is being
 * put away goes out at the top, with its lower edge last.
 */
@Composable
fun PlaceMap(
    pins: List<Pin>,
    modifier: Modifier = Modifier,
    lines: Lines = pins.lines(),
    shopNames: Boolean = true,
    here: Position? = null,
    size: MapSize = rememberMapSize(),
) {
    val window = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() }
    if (pins.isEmpty() && lines.ahead.isEmpty() || window < 480.dp) return

    val hasMap = mysteryTripApp().hasMap
    var broken by remember { mutableStateOf(false) }
    // Leaves room for the headline and the buttons.
    val tallest = (window - 340.dp).coerceAtLeast(Smallest)
    SideEffect { size.tallest = tallest.value }
    val height = size.height.dp.coerceAtMost(tallest)
    val frame = modifier
        .fillMaxWidth()
        .height(if (hasMap && !broken) height else Smallest)
        .background(SecretTheme.colors.quiet)

    if (hasMap && !broken) {
        val names = pins.joinToString { "${it.seq} ${it.name}" }
        val description = if (pins.isEmpty()) stringResource(R.string.map_way_only) else stringResource(R.string.map_places, names)
        DisposableEffect(size) {
            size.onScreen = true
            onDispose { size.onScreen = false }
        }
        Box(frame.clipToBounds().semantics { contentDescription = description }) {
            KakaoMapView(
                pins, lines, shopNames, here,
                onBroken = { broken = true },
                Modifier
                    .fillMaxWidth()
                    .wrapContentHeight(Alignment.Bottom, unbounded = true)
                    .height(height.coerceAtLeast(Smallest)),
            )
        }
        if (tallest > Smallest || size.closes) MapHandle(size)
        val note = when {
            size.closed -> stringResource(R.string.map_away)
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

private val Smallest = MapSize.SMALLEST.dp

/** The bar between the map and what is below it. Pulling it changes the size of the map, a tap makes it large or small. */
@Composable
private fun MapHandle(size: MapSize) {
    val density = LocalDensity.current.density
    val scope = rememberCoroutineScope()
    val name = stringResource(R.string.map_size)
    Box(
        Modifier
            .fillMaxWidth()
            .height(36.dp)
            .draggable(
                rememberDraggableState { size.pull(it / density) },
                Orientation.Vertical,
                onDragStopped = { size.settle() },
            )
            .clickable(
                interactionSource = null,
                indication = null,
                onClickLabel = stringResource(if (size.large) R.string.map_smaller else R.string.map_larger),
                role = Role.Button,
            ) { scope.launch { size.switch() } }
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
