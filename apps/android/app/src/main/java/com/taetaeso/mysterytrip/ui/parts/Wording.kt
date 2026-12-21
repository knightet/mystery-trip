package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.inSeoul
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

/** What to tell the traveller about a failure. Null means the server could not be reached. */
@Composable
fun ApiError?.message(): String = when {
    this == null -> stringResource(R.string.no_connection)
    screenLanguage() == "en" -> messageEn
    else -> messageKo
}

fun clockTime(time: ServerTime): String = time.inSeoul().format(DateTimeFormatter.ofPattern("HH:mm"))
