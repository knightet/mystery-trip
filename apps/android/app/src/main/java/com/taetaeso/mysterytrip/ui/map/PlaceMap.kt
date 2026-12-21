package com.taetaeso.mysterytrip.ui.map

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * The revealed places on a Kakao map, joined in the order they were visited.
 * Nothing at all while there is no place to show, or when the window is too low for a map and text.
 * @param way drawn as a dotted line
 * @param shopNames whether the map may name shops and sights. Not while the end of the line is still a secret
 *
 * Do not lay anything over it: the Kakao logo has to stay visible.
 */
@Composable
fun PlaceMap(pins: List<Pin>, modifier: Modifier = Modifier, way: Way? = null, shopNames: Boolean = true) {
    val window = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() }
    if (pins.isEmpty() || window < 480.dp) return

    val hasMap = mysteryTripApp().hasMap
    var broken by remember { mutableStateOf(false) }
    val frame = modifier
        .fillMaxWidth()
        .height(220.dp)
        .background(SecretTheme.colors.quiet)

    if (hasMap && !broken) {
        val names = pins.joinToString { "${it.seq} ${it.name}" }
        val description = stringResource(R.string.map_places, names)
        Box(frame.semantics { contentDescription = description }) {
            KakaoMapView(pins, way, shopNames, onBroken = { broken = true }, Modifier.fillMaxSize())
        }
        if (way != null) {
            Text(
                stringResource(R.string.map_way),
                Modifier.padding(start = 18.dp, end = 18.dp, top = 8.dp),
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
