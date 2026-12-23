package com.taetaeso.mysterytrip.ui.summary

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.TripDiary.PastTrip
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.SummaryStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.courses.ExtraCost
import com.taetaeso.mysterytrip.ui.courses.perPerson
import com.taetaeso.mysterytrip.ui.map.PlaceMap
import com.taetaeso.mysterytrip.ui.map.lines
import com.taetaeso.mysterytrip.ui.map.pins
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.NumberBadge
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.StampCount
import com.taetaeso.mysterytrip.ui.parts.WaitingScreen
import com.taetaeso.mysterytrip.ui.parts.dayText
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.time.LocalDate

/** Everything revealed at the end. */
@Composable
fun SummaryScreen(code: String, onNext: () -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { SummaryViewModel(app.tripApi, app.diary, code) }
    val summary = model.summary
    if (summary == null) {
        WaitingScreen(model.failure, onRetry = model::load, onGone = onNext)
    } else {
        Memories(summary, app.ways[code], app.diary.past.find { it.code == code }, app.catalog, onNext)
    }
}

@Composable
private fun Memories(summary: TripSummary, ways: Map<Int, StepRoute>, kept: PastTrip?, catalog: Catalog, onNext: () -> Unit) {
    val colors = SecretTheme.colors
    val english = screenLanguage() == "en"
    val region = catalog.region(summary.region, english)

    ScreenFrame(
        headline = stringResource(if (summary.complete) R.string.summary_headline else R.string.summary_headline_partly),
        note = stringResource(R.string.summary_visited, dayText(LocalDate.parse(summary.tripDate)), region, summary.visited),
        top = { PlaceMap(summary.pins, lines = summary.pins.lines(ways)) },
        buttons = { MainButton(stringResource(R.string.summary_next), onNext, Modifier.weight(1f)) },
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            StampCount(summary.stamps)
            if (summary.complete) {
                Surface(shape = CircleShape, color = colors.accentSoft, contentColor = colors.accent) {
                    Text(
                        stringResource(R.string.summary_badge, region),
                        Modifier.padding(horizontal = 14.dp, vertical = 5.dp),
                        style = Lettering.chip,
                    )
                }
            }
        }
        kept?.course?.let { course ->
            PlainCard {
                Row {
                    Text(
                        stringResource(R.string.summary_cost),
                        Modifier.weight(1f),
                        style = Lettering.body,
                        color = colors.textSoft,
                    )
                    Text(course.perPerson(R.string.per_person), style = Lettering.cardTitle)
                }
                ExtraCost(course.cost)
            }
        }
        Section(stringResource(R.string.summary_places))
        summary.steps.sortedBy { it.seq }.forEach { Place(it, catalog.category(it.category, english)) }
        if (!kept?.notes.isNullOrEmpty()) {
            Section(stringResource(R.string.summary_notes))
            kept.notes.values.forEach { PlainCard { Text(it, style = Lettering.body) } }
        }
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
private fun Place(step: SummaryStep, category: String) {
    val colors = SecretTheme.colors
    val arrivedAt = step.arrivedAt
    val result = when {
        arrivedAt == null -> R.string.summary_not_visited
        step.missionResult == MissionResult.PASSED -> R.string.summary_stamp
        else -> null
    }
    PlainCard {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            NumberBadge(step.seq)
            Column(Modifier.weight(1f)) {
                Text(step.name, style = Lettering.cardTitle)
                Text(
                    listOfNotNull(category, result?.let { stringResource(it) }).joinToString(" · "),
                    style = Lettering.note,
                    color = colors.textSoft,
                )
            }
            if (arrivedAt != null) Text(arrivedAt.inSeoul(), style = Lettering.note, color = colors.textSoft)
        }
    }
}
