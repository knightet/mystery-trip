package com.taetaeso.mysterytrip.ui.start

import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneOffset

// The calendar counts in milliseconds of UTC midnight, whatever the time zone.
private fun LocalDate.toCalendar(): Long = atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
private fun fromCalendar(millis: Long): LocalDate = Instant.ofEpochMilli(millis).atZone(ZoneOffset.UTC).toLocalDate()

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DatePick(date: LocalDate, earliest: LocalDate, onClose: () -> Unit, onPick: (LocalDate) -> Unit) {
    val state = rememberDatePickerState(
        initialSelectedDateMillis = date.toCalendar(),
        yearRange = earliest.year..earliest.year + 1,
        selectableDates = object : SelectableDates {
            override fun isSelectableDate(utcTimeMillis: Long) = utcTimeMillis >= earliest.toCalendar()
        },
    )
    DatePickerDialog(
        onDismissRequest = onClose,
        confirmButton = {
            DialogButton(R.string.ok) {
                state.selectedDateMillis?.let { onPick(fromCalendar(it)) }
                onClose()
            }
        },
        dismissButton = { DialogButton(R.string.cancel, onClose) },
    ) {
        DatePicker(state, Modifier.verticalScroll(rememberScrollState()))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TimePick(title: String, time: LocalTime, onClose: () -> Unit, onPick: (LocalTime) -> Unit) {
    val state = rememberTimePickerState(time.hour, time.minute, is24Hour = true)
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(title, style = Lettering.button) },
        text = { TimePicker(state, Modifier.verticalScroll(rememberScrollState())) },
        confirmButton = {
            DialogButton(R.string.ok) {
                onPick(LocalTime.of(state.hour, state.minute))
                onClose()
            }
        },
        dismissButton = { DialogButton(R.string.cancel, onClose) },
    )
}

@Composable
private fun DialogButton(text: Int, onClick: () -> Unit) {
    TextButton(onClick) { Text(stringResource(text), style = Lettering.cardTitle) }
}
