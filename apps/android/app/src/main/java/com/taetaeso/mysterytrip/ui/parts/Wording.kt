package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Failure
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Language the screens are shown in, the way the server wants it: "ko" or "en". */
@Composable
fun screenLanguage(): String = stringResource(R.string.language_code)

@Composable
fun won(amount: Int): String = stringResource(R.string.won, amount)

@Composable
fun duration(minutes: Int): String {
    val hours = minutes / 60
    val rest = minutes % 60
    return when {
        hours == 0 -> stringResource(R.string.duration_minutes, rest)
        rest == 0 -> stringResource(R.string.duration_hours, hours)
        else -> stringResource(R.string.duration_hours_minutes, hours, rest)
    }
}

@Composable
fun dayText(date: LocalDate): String =
    date.format(DateTimeFormatter.ofPattern(stringResource(R.string.day_pattern), Locale.forLanguageTag(screenLanguage())))

/** When a trip begins that is [days] ahead. */
@Composable
fun leaveIn(days: Int): String =
    if (days == 1) stringResource(R.string.trip_leave_tomorrow) else stringResource(R.string.trip_leave_later, days)

/** What to tell the traveller. The server writes its own messages. */
@Composable
fun Failure.message(): String = when {
    error == null -> stringResource(if (offline) R.string.no_connection else R.string.no_answer)
    screenLanguage() == "en" -> error.messageEn
    else -> error.messageKo
}
