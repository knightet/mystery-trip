package com.taetaeso.mysterytrip.ui.generating

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** Waiting for the server to build three courses. The waiting itself comes with C2. */
@Composable
fun GeneratingScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.generating_headline),
        buttons = { MainButton(stringResource(R.string.generating_next), onNext, Modifier.weight(1f)) },
    ) {}
}
