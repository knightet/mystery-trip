package com.taetaeso.mysterytrip.ui.courses

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.courses.CoursesViewModel.Work
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.ScreenFrame
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.start.icon
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.launch

/** Three hats, one course in each. */
@Composable
fun CoursesScreen(onBack: () -> Unit, onLeave: (tripCode: String) -> Unit) {
    val app = mysteryTripApp()
    val model = viewModel { CoursesViewModel(app.planner, app.tripApi, app.diary, app.bases) }
    val offer = model.offer

    LaunchedEffect(offer == null) { if (offer == null) onBack() }
    LaunchedEffect(model.tripCode) { model.tripCode?.let(onLeave) }

    if (offer != null) HatChoice(model, offer, app.catalog, onBack)
}

@Composable
private fun HatChoice(model: CoursesViewModel, offer: GenerateResponse, catalog: Catalog, onBack: () -> Unit) {
    val lang = screenLanguage()
    val table = rememberHatTableState(offer, offer.cards.size)
    val scope = rememberCoroutineScope()
    val redrawing = model.work == Work.REDRAWING

    ScreenFrame(
        title = stringResource(R.string.courses_title),
        onBack = onBack,
        headline = stringResource(if (redrawing) R.string.courses_redrawing else R.string.courses_headline),
        note = if (redrawing) null else stringResource(R.string.courses_how),
        buttons = {
            SideButton(
                stringResource(R.string.courses_redraw, model.redrawsLeft),
                { model.redraw(lang) },
                Modifier.weight(1f),
                enabled = model.redrawsLeft > 0 && model.work == Work.NONE && !table.busy,
                icon = R.drawable.ic_redraw,
            )
        },
    ) {
        RevealModeLine(offer.revealMode, catalog)
        if (offer.fallback) Note(stringResource(R.string.courses_fallback), warning = true)
        if (model.shown == null) FailureText(model.failure)

        if (redrawing) {
            ShufflingHats()
            WaitingTips(Modifier.padding(top = 12.dp))
        } else {
            val faces = offer.cards.mapIndexed { index, card ->
                hatFace(hatLetter(index), catalog.region(card.region, english = lang == "en"), index in model.seen)
            }
            HatTable(table, faces, onOpened = model::show)
            offer.cards.forEachIndexed { index, card ->
                if (index in model.seen) {
                    CourseRow(hatLetter(index), card, catalog, enabled = !table.busy) { model.show(index) }
                }
            }
        }
    }

    model.shown?.let { index ->
        CourseDialog(
            hatLetter(index),
            offer.cards[index],
            catalog,
            leaving = model.work == Work.LEAVING,
            failure = model.failure,
            onClose = { if (model.hide()) scope.launch { table.close() } },
            onLeave = model::leave,
        )
    }
}

private fun hatLetter(index: Int) = ('A' + index).toString()

/** The region is written under a hat only after it has been looked into. */
@Composable
private fun hatFace(letter: String, region: String, seen: Boolean) =
    if (seen) {
        HatFace(
            stringResource(R.string.hat_seen_label, letter, region),
            stringResource(R.string.hat_seen_spoken, letter, region),
            seen = true,
        )
    } else {
        HatFace(letter, stringResource(R.string.hat_spoken, letter), seen = false)
    }

@Composable
private fun RevealModeLine(mode: RevealMode, catalog: Catalog) {
    val colors = SecretTheme.colors
    val name = catalog.revealModes.find { it.code == mode }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        if (name != null) {
            Surface(shape = CircleShape, color = colors.accentSoft, contentColor = colors.accent) {
                Row(
                    Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(painterResource(mode.icon), null, Modifier.size(16.dp))
                    Text(if (screenLanguage() == "en") name.nameEn else name.nameKo, style = Lettering.chip)
                }
            }
        }
        Text(stringResource(mode.whatIsShown()), style = Lettering.note, color = colors.textSoft)
    }
}

@StringRes
private fun RevealMode.whatIsShown() = when (this) {
    RevealMode.FULL -> R.string.courses_full
    RevealMode.PARTIAL -> R.string.courses_partial
    RevealMode.RANDOM -> R.string.courses_random
}
