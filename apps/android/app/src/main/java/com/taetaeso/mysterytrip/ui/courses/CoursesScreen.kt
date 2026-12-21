package com.taetaeso.mysterytrip.ui.courses

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame

/** Three candidate courses to choose from. The hats come with C2. */
@Composable
fun CoursesScreen(onNext: () -> Unit) {
    ScreenFrame(
        headline = stringResource(R.string.courses_headline),
        buttons = { MainButton(stringResource(R.string.courses_next), onNext, Modifier.weight(1f)) },
    ) {}
}
