package com.taetaeso.mysterytrip.ui.summary

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** Everything revealed at the end. Comes with C3. */
@Composable
fun SummaryScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.summary_headline),
        buttons = { MainButton(stringResource(R.string.summary_next), onNext, Modifier.weight(1f)) },
    ) {}
}
