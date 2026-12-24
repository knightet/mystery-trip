package com.taetaeso.mysterytrip.ui.home

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.TripDiary.PastTrip
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.time.Clock
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

/**
 * The trips that are over, on a calendar: a dot on each day with a trip, and below it the trips of the chosen day.
 * It opens at the trip finished last.
 *
 * @param trips not empty, the one finished last first
 * @param onOpen with the code of a trip
 */
@Composable
fun PastJourneys(trips: List<PastTrip>, onOpen: (String) -> Unit) {
    val today = Clock.systemUTC().nowInSeoul().toLocalDate()
    val days = trips.byDay()
    // Another trip finished: the calendar opens there, and not where it was left.
    key(trips.first().code) {
        var month by rememberSaveable { mutableStateOf(YearMonth.from(trips.first().day)) }
        var chosen by rememberSaveable { mutableStateOf<LocalDate?>(trips.first().day) }
        PlainCard {
            Month(
                month,
                trips = trips.count { YearMonth.from(it.day) == month },
                months = days.keys.months(today),
                onTurn = {
                    month = it
                    chosen = days.keys.lastIn(it)
                },
            )
            Row {
                Week.forEach { day ->
                    Text(
                        day.getDisplayName(TextStyle.NARROW, Locale.forLanguageTag(screenLanguage())),
                        Modifier
                            .weight(1f)
                            .clearAndSetSemantics {}, // each day says its own
                        style = Lettering.chip,
                        color = SecretTheme.colors.textSoft,
                        textAlign = TextAlign.Center,
                    )
                }
            }
            Column {
                month.weeks().forEach { week ->
                    Row {
                        week.forEach { day ->
                            Box(Modifier.weight(1f), contentAlignment = Alignment.TopCenter) {
                                if (day != null) {
                                    DayInMonth(day, days[day]?.size ?: 0, today = day == today, chosen = day == chosen) { chosen = day }
                                }
                            }
                        }
                    }
                }
            }
        }
        val shown = days[chosen]
        if (shown == null) {
            Text(stringResource(R.string.home_month_empty), style = Lettering.note, color = SecretTheme.colors.textSoft)
        } else {
            DayTrips(shown.first().day, shown, onOpen)
        }
    }
}

@Composable
private fun Month(month: YearMonth, trips: Int, months: ClosedRange<YearMonth>, onTurn: (YearMonth) -> Unit) {
    val pattern = DateTimeFormatter.ofPattern(stringResource(R.string.month_pattern), Locale.forLanguageTag(screenLanguage()))
    Row(verticalAlignment = Alignment.CenterVertically) {
        Turn(R.string.home_month_before, enabled = month > months.start) { onTurn(month.minusMonths(1)) }
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(month.format(pattern), style = Lettering.cardTitle)
            if (trips > 0) {
                Text(stringResource(R.string.home_month_trips, trips), style = Lettering.note, color = SecretTheme.colors.textSoft)
            }
        }
        Turn(R.string.home_month_after, enabled = month < months.endInclusive, Modifier.rotate(180f)) { onTurn(month.plusMonths(1)) }
    }
}

@Composable
private fun Turn(name: Int, enabled: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    IconButton(onClick, enabled = enabled) {
        Icon(
            painterResource(R.drawable.ic_back),
            stringResource(name),
            modifier.size(20.dp),
            tint = if (enabled) colors.text else colors.textOff.copy(alpha = 0.4f),
        )
    }
}

/** Only a day with [trips] can be chosen. */
@Composable
private fun DayInMonth(day: LocalDate, trips: Int, today: Boolean, chosen: Boolean, onChoose: () -> Unit) {
    val colors = SecretTheme.colors
    val name = stringResource(R.string.home_day_trips, dayText(day), trips)
    Column(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .then(
                if (trips == 0) Modifier
                else Modifier
                    .clip(RoundedCornerShape(12.dp))
                    .selectable(chosen, role = Role.Button, onClick = onChoose)
                    .semantics { contentDescription = name },
            )
            .padding(top = 4.dp),
        verticalArrangement = Arrangement.spacedBy(3.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier
                .size(32.dp)
                .then(if (chosen) Modifier.background(colors.accent, CircleShape) else Modifier)
                .then(if (today && !chosen) Modifier.border(1.dp, colors.textOff, CircleShape) else Modifier),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                day.dayOfMonth.toString(),
                style = if (trips > 0) Lettering.cardTitle else Lettering.body,
                color = when {
                    chosen -> colors.onAccent
                    trips > 0 -> colors.text
                    else -> colors.textSoft
                },
            )
        }
        if (trips > 0) {
            Box(
                Modifier
                    .size(6.dp)
                    .background(colors.accent, CircleShape),
            )
        }
    }
}

/** The trips of one day in one card. A day with many shows the first [ShownFirst] until asked for the rest. */
@Composable
private fun DayTrips(day: LocalDate, trips: List<PastTrip>, onOpen: (String) -> Unit) {
    val colors = SecretTheme.colors
    var all by rememberSaveable(day) { mutableStateOf(false) }
    PlainCard {
        Text(stringResource(R.string.home_day_trips, dayText(day), trips.size), style = Lettering.note, color = colors.textSoft)
        Column {
            (if (all) trips else trips.take(ShownFirst)).forEachIndexed { index, trip ->
                if (index > 0) HorizontalDivider(color = colors.line)
                Memory(trip) { onOpen(trip.code) }
            }
        }
        if (trips.size > ShownFirst) {
            TextButton({ all = !all }, Modifier.align(Alignment.CenterHorizontally)) {
                Text(
                    if (all) stringResource(R.string.home_day_less) else stringResource(R.string.home_day_more, trips.size - ShownFirst),
                    style = Lettering.cardTitle,
                )
            }
        }
    }
}

@Composable
private fun Memory(trip: PastTrip, onOpen: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onOpen)
            .heightIn(min = 48.dp)
            .padding(vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(tripTo(trip.region), Modifier.weight(1f), style = Lettering.cardTitle)
        Text(stringResource(R.string.home_past_note, trip.stopCount, trip.stamps), style = Lettering.note, color = SecretTheme.colors.textSoft)
    }
}

/** How many trips of a day are there at first, so a full day does not fill the home screen. */
private const val ShownFirst = 3

/** The days of the week, from Sunday on. */
private val Week = List(7) { DayOfWeek.SUNDAY.plus(it.toLong()) }

/** As many places as the trip shows when it is opened. */
internal val PastTrip.stopCount: Int
    get() = stops ?: course?.let { it.places?.size ?: it.categorySequence?.size } ?: visited

internal val PastTrip.day: LocalDate get() = LocalDate.parse(date)

internal fun List<PastTrip>.byDay(): Map<LocalDate, List<PastTrip>> = groupBy { it.day }

/** The weeks of a month, from Sunday on. Null where a day belongs to another month. */
internal fun YearMonth.weeks(): List<List<LocalDate?>> {
    val before = atDay(1).dayOfWeek.value % 7
    return (List(before) { null } + (1..lengthOfMonth()).map { atDay(it) })
        .chunked(7)
        .map { week -> week + List(7 - week.size) { null } }
}

/** The months to turn through: every one with a trip, and the one it is now. A trip may lie ahead of [today]. */
internal fun Set<LocalDate>.months(today: LocalDate): ClosedRange<YearMonth> =
    YearMonth.from(minOf(today, min()))..YearMonth.from(maxOf(today, max()))

/** The last day with a trip in that month. */
internal fun Set<LocalDate>.lastIn(month: YearMonth): LocalDate? = filter { YearMonth.from(it) == month }.maxOrNull()
