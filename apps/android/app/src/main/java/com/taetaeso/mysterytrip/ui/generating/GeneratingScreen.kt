package com.taetaeso.mysterytrip.ui.generating

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.courses.ShufflingHats
import com.taetaeso.mysterytrip.ui.courses.WaitingTips
import com.taetaeso.mysterytrip.ui.generating.GeneratingViewModel.Stage
import com.taetaeso.mysterytrip.ui.generating.GeneratingViewModel.State
import com.taetaeso.mysterytrip.ui.parts.FailureNumber
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.message
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering

/** Waiting for the three courses, up to a minute. */
@Composable
fun GeneratingScreen(onDone: () -> Unit, onGiveUp: () -> Unit) {
    val app = mysteryTripApp()
    val lang = screenLanguage()
    val model = viewModel { GeneratingViewModel(app.planner, lang) }
    val state = model.state

    LaunchedEffect(state) {
        when (state) {
            State.Done -> onDone()
            State.NothingToDo -> onGiveUp()
            else -> Unit
        }
    }

    if (state is State.Failed) {
        ScreenFrame(
            headline = stringResource(R.string.generating_failed),
            buttons = {
                SideButton(stringResource(R.string.generating_change), onGiveUp)
                MainButton(stringResource(R.string.try_again), model::generate, Modifier.weight(1f))
            },
        ) {
            Text(state.failure.message(), style = Lettering.body)
            FailureNumber(state.failure)
        }
        return
    }

    ScreenFrame(
        headline = stringResource(R.string.generating_headline),
        note = stringResource(R.string.generating_note),
        buttons = { SideButton(stringResource(R.string.cancel), onGiveUp, Modifier.weight(1f)) },
    ) {
        ShufflingHats(Modifier.padding(top = 24.dp))
        val stage = (state as? State.Working)?.stage ?: Stage.ALMOST
        Text(
            stringResource(
                when (stage) {
                    Stage.PICKING -> R.string.generating_picking
                    Stage.CHECKING -> R.string.generating_checking
                    Stage.ALMOST -> R.string.generating_almost
                },
            ),
            Modifier
                .fillMaxWidth()
                .semantics { liveRegion = LiveRegionMode.Polite },
            style = Lettering.cardTitle,
            textAlign = TextAlign.Center,
        )
        WaitingTips(Modifier.padding(top = 12.dp))
    }
}
