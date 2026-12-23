package com.taetaeso.mysterytrip.ui.courses

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.model.CourseCard
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.duration
import com.taetaeso.mysterytrip.ui.parts.rideIcon
import com.taetaeso.mysterytrip.ui.parts.rideMode
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * The stops in order, as far as the reveal mode tells: names, or categories, or nothing.
 * Never filled in from anywhere else.
 */
@Composable
private fun CourseCard.stops(catalog: Catalog): List<String> {
    val english = screenLanguage() == "en"
    return places?.sortedBy { it.seq }?.map { it.name }
        ?: categorySequence?.map { catalog.category(it, english) }
        ?: emptyList()
}

/** @param text around the amount. Where transport is named beside it, [R.string.per_person] is enough */
@Composable
fun CourseCard.perPerson(@StringRes text: Int = R.string.transport_each): String {
    val amount = won(cost.transit)
    return stringResource(text, if (cost.isEstimate) stringResource(R.string.about, amount) else amount)
}

/** What came out of a hat. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CourseDialog(
    letter: String,
    card: CourseCard,
    catalog: Catalog,
    leaving: Boolean,
    failure: Failure?,
    onClose: () -> Unit,
    onLeave: () -> Unit,
) {
    val colors = SecretTheme.colors
    val stops = card.stops(catalog)
    Dialog(onDismissRequest = onClose) {
        Surface(
            shape = RoundedCornerShape(24.dp),
            color = colors.card,
            contentColor = colors.text,
            border = BorderStroke(1.5.dp, colors.accent),
        ) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Surface(shape = CircleShape, color = colors.accentSoft, contentColor = colors.accent) {
                    Text(
                        stringResource(R.string.hat_name, letter),
                        Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
                        style = Lettering.chip,
                    )
                }
                Column {
                    Text(
                        catalog.region(card.region, english = screenLanguage() == "en"),
                        Modifier.semantics { heading() },
                        style = Lettering.placeName,
                    )
                    Text(card.title, style = Lettering.note, color = colors.textSoft)
                }
                if (stops.isNotEmpty()) {
                    Column {
                        Text(stringResource(R.string.course_stops, stops.size), style = Lettering.chip, color = colors.accent)
                        // Each in its own text, so that a line never ends in the middle of one.
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            stops.forEachIndexed { index, stop ->
                                Text(if (index < stops.lastIndex) "$stop →" else stop, style = Lettering.cardTitle)
                            }
                        }
                    }
                }
                HorizontalDivider(color = colors.line)
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    CourseFact(R.drawable.ic_clock, R.string.course_time, stringResource(R.string.about, duration(card.durationMin)))
                    CourseFact(R.drawable.ic_won, R.string.course_cost, card.perPerson())
                    card.outboundBus?.let {
                        CourseFact(
                            rideIcon(it.mode),
                            R.string.course_ride,
                            stringResource(R.string.course_outbound, it.departAt.inSeoul(), terminal(it.fromTerminal), rideMode(it.mode)),
                        )
                    }
                    card.returnTime?.let { CourseFact(R.drawable.ic_home, R.string.course_return, it.inSeoul()) }
                }
                if (card.outboundRides.orEmpty().size > 1 || card.returnRides.orEmpty().size > 1) {
                    PicturedText(stringResource(R.string.course_change), R.drawable.ic_redraw)
                }
                if (card.bookingRecommended) PicturedText(stringResource(R.string.course_book_ahead), R.drawable.ic_ticket, color = colors.accent)
                ExtraCost(card.cost, menuHint = true)
                FailureText(failure)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SideButton(stringResource(R.string.course_close), onClose, Modifier.weight(1f), enabled = !leaving)
                    MainButton(stringResource(R.string.courses_next), onLeave, Modifier.weight(1f), enabled = !leaving)
                }
            }
        }
    }
}

/** Plain text, as nothing here can be pressed. */
@Composable
private fun CourseFact(@DrawableRes icon: Int, @StringRes name: Int, value: String) = Row(
    Modifier
        .fillMaxWidth()
        .semantics(mergeDescendants = true) {},
    horizontalArrangement = Arrangement.spacedBy(12.dp),
) {
    PicturedText(stringResource(name), icon, style = Lettering.body, tint = SecretTheme.colors.accent)
    Text(value, Modifier.weight(1f), style = Lettering.cardTitle, textAlign = TextAlign.End)
}

/** One line per hat looked into, to compare them without opening the hats again. */
@Composable
fun CourseRow(letter: String, card: CourseCard, catalog: Catalog, enabled: Boolean, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    val stops = card.stops(catalog)
    Surface(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(14.dp),
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(letter, style = Lettering.keyword, color = colors.accent)
            Column(Modifier.weight(1f)) {
                Text(
                    stringResource(R.string.course_name, catalog.region(card.region, screenLanguage() == "en"), card.title),
                    style = Lettering.cardTitle,
                )
                if (stops.isNotEmpty()) {
                    Text(stops.joinToString(" → "), style = Lettering.chip, color = colors.textSoft)
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(stringResource(R.string.about, duration(card.durationMin)), style = Lettering.chip)
                Text(card.perPerson(), style = Lettering.chip)
            }
        }
    }
}
