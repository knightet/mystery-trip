package com.taetaeso.mysterytrip.ui.returning

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** How to get home. Comes with C3. */
@Composable
fun ReturnScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.return_headline),
        buttons = { MainButton(stringResource(R.string.return_next), onNext, Modifier.weight(1f)) },
    ) {}
}
