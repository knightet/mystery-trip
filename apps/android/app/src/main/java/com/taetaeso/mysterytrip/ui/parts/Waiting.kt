package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.delay
import java.time.Duration
import kotlin.time.Duration.Companion.milliseconds
import kotlin.time.Duration.Companion.seconds

/**
 * In place of a trip screen that has nothing to show yet: still asking, or it went wrong.
 *
 * @param onGone leads away from a trip the server no longer knows
 */
@Composable
fun WaitingScreen(failure: Failure?, onRetry: () -> Unit, onGone: () -> Unit) {
    ScreenFrame(
        headline = stringResource(
            when {
                failure == null -> R.string.loading
                failure.tripGone -> R.string.trip_gone
                else -> R.string.loading_failed
            },
        ),
        buttons = {
            when {
                failure == null -> Unit
                failure.tripGone -> MainButton(stringResource(R.string.summary_next), onGone, Modifier.weight(1f))
                else -> MainButton(stringResource(R.string.try_again), onRetry, Modifier.weight(1f))
            }
        },
    ) {
        if (failure == null) {
            Box(
                Modifier
                    .fillMaxWidth()
                    .padding(top = 48.dp),
                contentAlignment = Alignment.Center,
            ) { CircularProgressIndicator() }
        }
        FailureText(failure)
    }
}

@Composable
fun FailureText(failure: Failure?) {
    if (failure == null) return
    Column {
        Text(
            failure.message(),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            style = Lettering.note,
            color = SecretTheme.colors.warning,
        )
        FailureNumber(failure)
    }
}

/** What the server calls this question in its log, so that whoever asks for help can be helped. Nothing if it did not say. */
@Composable
fun FailureNumber(failure: Failure) {
    val number = failure.error?.requestId ?: return
    SelectionContainer {
        Text(stringResource(R.string.failure_number, number), style = Lettering.chip, color = SecretTheme.colors.textSoft)
    }
}

/** Whether that time has come. Changes by itself while the screen is open. */
@Composable
fun ServerTime.isPast(): Boolean {
    val clock = mysteryTripApp().clock
    val past by produceState(clock.instant() >= toInstant(), this) {
        while (true) {
            val left = Duration.between(clock.instant(), toInstant()).toMillis().milliseconds
            value = !left.isPositive()
            // On the dot, but look again now and then: the phone may have slept or its clock may have been set.
            delay(if (value) 15.seconds else left.coerceIn(1.milliseconds, 15.seconds))
        }
    }
    return past
}
