package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** The trip itself: tags, arriving, missions. Comes with C3. */
@Composable
fun TripScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.trip_headline),
        buttons = { MainButton(stringResource(R.string.trip_next), onNext, Modifier.weight(1f)) },
    ) {}
}
