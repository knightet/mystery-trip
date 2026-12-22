package com.taetaeso.mysterytrip.ui.start

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.data.model.Intensity
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.time.LocalDate
import java.time.LocalTime
import java.time.temporal.ChronoUnit

/** Where to start and end, people, budget, date, hours, pace and reveal mode. Where the trip goes is never asked. */
@Composable
fun StartScreen(onBack: () -> Unit, onNext: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { StartViewModel(app.clock, app.planner, app.tripApi) }
    StartForm(
        wish = model.wish,
        problem = model.problem,
        today = model.today,
        catalog = app.catalog,
        onChange = model::change,
        onBack = onBack,
        onNext = { if (model.submit()) onNext() },
    )
}

private enum class Picker { START, END, DATE, DEPARTURE, RETURN }

@Composable
fun StartForm(
    wish: TripWish,
    problem: TripWish.Problem?,
    today: LocalDate,
    catalog: Catalog,
    onChange: (TripWish.() -> TripWish) -> Unit,
    onBack: () -> Unit,
    onNext: () -> Unit,
) {
    val english = screenLanguage() == "en"
    var picker by rememberSaveable { mutableStateOf<Picker?>(null) }

    ScreenFrame(
        title = stringResource(R.string.start_title),
        onBack = onBack,
        headline = stringResource(R.string.start_headline),
        note = stringResource(R.string.start_note),
        buttons = {
            MainButton(stringResource(R.string.start_next), onNext, Modifier.weight(1f), enabled = problem == null)
        },
    ) {
        Section(stringResource(R.string.start_bases))
        BaseField(stringResource(R.string.start_base), wish.start, R.drawable.ic_here, empty = "") { picker = Picker.START }
        BaseField(stringResource(R.string.end_base), wish.end, R.drawable.ic_home, empty = stringResource(R.string.base_same)) { picker = Picker.END }

        Section(stringResource(R.string.start_people))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            PeopleCounter(stringResource(R.string.start_men), wish.men, { onChange { copy(men = it) } }, Modifier.weight(1f))
            PeopleCounter(stringResource(R.string.start_women), wish.women, { onChange { copy(women = it) } }, Modifier.weight(1f))
        }
        ProblemText(problem.takeIf { it == TripWish.Problem.NOBODY })

        BudgetSlider(wish.budget) { onChange { copy(budget = it) } }

        Section(stringResource(R.string.start_date))
        PickField(daysAhead(today, wish.date), dayText(wish.date), R.drawable.ic_calendar) { picker = Picker.DATE }

        Section(stringResource(R.string.start_hours))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            PickField(stringResource(R.string.start_departure), wish.departAt.toString(), null, Modifier.weight(1f)) {
                picker = Picker.DEPARTURE
            }
            PickField(stringResource(R.string.start_return), wish.returnAt.toString(), null, Modifier.weight(1f)) {
                picker = Picker.RETURN
            }
        }
        ProblemText(problem.takeIf { it != TripWish.Problem.NOBODY })

        Section(stringResource(R.string.start_pace))
        Options(
            catalog.intensities.map {
                Option(it.code, if (english) it.nameEn else it.nameKo, stringResource(it.code.explanation()))
            },
            wish.intensity,
        ) { onChange { copy(intensity = it) } }

        Section(stringResource(R.string.start_reveal))
        Options(
            catalog.revealModes.map {
                Option(it.code, if (english) it.nameEn else it.nameKo, stringResource(it.code.explanation()))
            },
            wish.revealMode,
        ) { onChange { copy(revealMode = it) } }
    }

    when (picker) {
        Picker.START -> BasePicker(stringResource(R.string.start_base), onClose = { picker = null }) { onChange { copy(start = it) } }
        Picker.END -> BasePicker(
            stringResource(R.string.end_base), same = { onChange { copy(end = null) } }, onClose = { picker = null },
        ) { onChange { copy(end = it) } }
        Picker.DATE -> DatePick(wish.date, earliest = today, onClose = { picker = null }) { onChange { copy(date = it) } }
        Picker.DEPARTURE -> TimePick(
            stringResource(R.string.start_departure), wish.departAt, onClose = { picker = null },
        ) { time: LocalTime -> onChange { copy(departAt = time) } }
        Picker.RETURN -> TimePick(
            stringResource(R.string.start_return), wish.returnAt, onClose = { picker = null },
        ) { time: LocalTime -> onChange { copy(returnAt = time) } }
        null -> Unit
    }
}

@Composable
private fun Section(text: String) {
    Text(
        text,
        Modifier
            .padding(top = 6.dp)
            .semantics { heading() },
        style = Lettering.cardTitle,
    )
}

@Composable
private fun ProblemText(problem: TripWish.Problem?) {
    if (problem == null) return
    val text = when (problem) {
        TripWish.Problem.NOBODY -> R.string.problem_nobody
        TripWish.Problem.ALREADY_PAST -> R.string.problem_past
        TripWish.Problem.RETURNS_BEFORE_LEAVING -> R.string.problem_return
    }
    Text(
        stringResource(text),
        Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        style = Lettering.note,
        color = SecretTheme.colors.warning,
    )
}

@Composable
private fun daysAhead(today: LocalDate, date: LocalDate): String =
    when (val days = ChronoUnit.DAYS.between(today, date).toInt()) {
        0 -> stringResource(R.string.date_today)
        1 -> stringResource(R.string.date_tomorrow)
        else -> stringResource(R.string.date_days_ahead, days)
    }

private fun Intensity.explanation() = when (this) {
    Intensity.HARD -> R.string.pace_hard
    Intensity.NORMAL -> R.string.pace_normal
    Intensity.RELAXED -> R.string.pace_relaxed
}

private fun RevealMode.explanation() = when (this) {
    RevealMode.FULL -> R.string.reveal_full
    RevealMode.PARTIAL -> R.string.reveal_partial
    RevealMode.RANDOM -> R.string.reveal_random
}
