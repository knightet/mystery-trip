package com.taetaeso.mysterytrip.ui.start

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** People, budget, date, hours, pace and reveal mode. The form comes with C2. */
@Composable
fun StartScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.start_headline),
        note = stringResource(R.string.start_note),
        buttons = { MainButton(stringResource(R.string.start_next), onNext, Modifier.weight(1f)) },
    ) {}
}
