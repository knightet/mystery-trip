package com.taetaeso.mysterytrip.ui.start

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.ui.parts.SectionTitle
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlin.math.roundToInt

private val FieldShape = RoundedCornerShape(14.dp)

@Composable
fun PeopleCounter(label: String, count: Int, onChange: (Int) -> Unit, modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    Row(
        modifier
            .background(colors.card, FieldShape)
            .border(1.dp, colors.line, FieldShape)
            .padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, Modifier.weight(1f), style = Lettering.body, color = colors.textSoft)
        RoundIcon(R.drawable.ic_minus, stringResource(R.string.count_less, label), enabled = count > 0) {
            onChange(count - 1)
        }
        Text(
            stringResource(R.string.count_people, count),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            style = Lettering.cardTitle,
        )
        RoundIcon(
            R.drawable.ic_plus,
            stringResource(R.string.count_more, label),
            enabled = count < TripWish.MAX_PER_GENDER,
        ) { onChange(count + 1) }
    }
}

/** Looks 30dp, can be pressed on 48dp. */
@Composable
private fun RoundIcon(@DrawableRes icon: Int, spoken: String, enabled: Boolean, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    IconButton(
        onClick,
        Modifier.size(48.dp),
        enabled = enabled,
        colors = IconButtonDefaults.iconButtonColors(contentColor = colors.text, disabledContentColor = colors.textOff),
    ) {
        Box(
            Modifier
                .size(30.dp)
                .background(colors.quiet, RoundedCornerShape(9.dp)),
            contentAlignment = Alignment.Center,
        ) { Icon(painterResource(icon), spoken, Modifier.size(16.dp)) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BudgetSlider(budget: Int, onChange: (Int) -> Unit) {
    val colors = SecretTheme.colors
    val range = TripWish.Budgets
    val label = stringResource(R.string.start_budget)
    val amount = won(budget)
    Column {
        SectionTitle(stringResource(R.string.start_budget_is, amount), R.drawable.ic_won)
        Text(stringResource(R.string.start_budget_note).emphasized(), style = Lettering.note, color = colors.textSoft)
        Slider(
            value = budget.toFloat(),
            onValueChange = { onChange((it / TripWish.BUDGET_STEP).roundToInt() * TripWish.BUDGET_STEP) },
            modifier = Modifier.semantics {
                contentDescription = label
                stateDescription = amount
            },
            valueRange = range.first.toFloat()..range.last.toFloat(),
            steps = (range.last - range.first) / TripWish.BUDGET_STEP - 1,
            thumb = {
                Box(
                    Modifier
                        .size(22.dp)
                        .background(colors.background, CircleShape)
                        .border(3.dp, colors.accent, CircleShape),
                )
            },
            track = {
                val filled = (budget - range.first).toFloat() / (range.last - range.first)
                Box(
                    Modifier
                        .fillMaxWidth()
                        .height(6.dp)
                        .clip(CircleShape)
                        .background(colors.line),
                ) {
                    Box(
                        Modifier
                            .fillMaxWidth(filled)
                            .height(6.dp)
                            .background(colors.accent),
                    )
                }
            },
        )
        Row(horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
            Text(won(range.first), style = Lettering.chip, color = colors.textSoft)
            Text(won(range.last), style = Lettering.chip, color = colors.textSoft)
        }
    }
}

/** A value that opens a picker when pressed. */
@Composable
fun PickField(
    label: String,
    value: String,
    @DrawableRes icon: Int,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onClick,
        modifier = modifier
            .fillMaxWidth()
            .semantics { role = Role.Button },
        shape = FieldShape,
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(label, style = Lettering.chip, color = colors.textSoft)
                Text(value, style = Lettering.cardTitle)
            }
            Icon(painterResource(icon), null, Modifier.size(22.dp), tint = colors.accent)
        }
    }
}

data class Option<T>(val value: T, val name: String, val explanation: String, @param:DrawableRes val icon: Int? = null)

@Composable
fun <T> Options(options: List<Option<T>>, chosen: T, onChoose: (T) -> Unit) {
    val colors = SecretTheme.colors
    Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { option ->
            val selected = option.value == chosen
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 56.dp)
                    .clip(FieldShape)
                    .background(colors.card)
                    .border(1.dp, if (selected) colors.accent else colors.line, FieldShape)
                    .selectable(selected, role = Role.RadioButton) { onChoose(option.value) }
                    .padding(horizontal = 14.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    Modifier
                        .size(20.dp)
                        .border(if (selected) 6.dp else 1.5.dp, if (selected) colors.accent else colors.textOff, CircleShape),
                )
                Column(Modifier.weight(1f)) {
                    Text(option.name, style = Lettering.cardTitle)
                    Text(option.explanation, style = Lettering.note, color = colors.textSoft)
                }
                option.icon?.let {
                    Icon(painterResource(it), null, Modifier.size(22.dp), tint = if (selected) colors.accent else colors.textOff)
                }
            }
        }
    }
}
