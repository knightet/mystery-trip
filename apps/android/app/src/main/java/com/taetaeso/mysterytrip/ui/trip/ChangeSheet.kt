package com.taetaeso.mysterytrip.ui.trip

import android.widget.Toast
import androidx.annotation.DrawableRes
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.ChangeAction
import com.taetaeso.mysterytrip.data.model.ChatRole
import com.taetaeso.mysterytrip.data.model.TripChange
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.parts.won
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlin.math.abs

/** Opens the talk about changing the plan. Nothing at all while the server does not offer it. */
@Composable
fun ChangeButton(model: TripViewModel, trip: TripPublic) {
    if (!trip.canChat) return
    var talking by rememberSaveable { mutableStateOf(false) }
    SideButton(stringResource(R.string.change_open), { talking = true }, Modifier.fillMaxWidth(), icon = R.drawable.ic_chat)
    if (talking) ChangeSheet(model) { talking = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChangeSheet(model: TripViewModel, onClose: () -> Unit) {
    val app = mysteryTripApp()
    val talk = viewModel(key = "change ${model.code}") { ChangeViewModel(app.tripApi, model.code) }
    val colors = SecretTheme.colors
    val context = LocalContext.current
    val done = stringResource(R.string.change_done)
    val take = {
        talk.take(
            onChanged = { trip ->
                model.changed(trip)
                onClose()
                Toast.makeText(context.applicationContext, done, Toast.LENGTH_LONG).show()
            },
            onGone = model::lookAgain,
        )
    }

    ModalBottomSheet(
        // Turning the phone does not come through here, so the talk goes on after that.
        onDismissRequest = {
            talk.clear()
            onClose()
        },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = colors.background,
        contentColor = colors.text,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .imePadding()
                .padding(start = 18.dp, end = 18.dp, bottom = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            val scroll = rememberScrollState()
            LaunchedEffect(talk.lines.size, talk.work, talk.failure, scroll.maxValue) { scroll.animateScrollTo(scroll.maxValue) }
            Column(
                Modifier
                    .weight(1f, fill = false)
                    .verticalScroll(scroll),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(stringResource(R.string.change_title), Modifier.semantics { heading() }, style = Lettering.headline)
                Text(stringResource(R.string.change_intro).emphasized(), style = Lettering.body)
                PicturedText(stringResource(R.string.change_privacy), R.drawable.ic_lock)
                talk.lines.forEachIndexed { index, line ->
                    Bubble(line, newest = index == talk.lines.lastIndex)
                    line.proposal?.let {
                        Proposal(it, open = it == talk.open, busy = talk.work != ChangeViewModel.Work.NONE, onTake = take, onLeave = talk::turnDown)
                    }
                }
                when (talk.work) {
                    ChangeViewModel.Work.ASKING -> Note(stringResource(R.string.change_thinking))
                    ChangeViewModel.Work.CHANGING -> Note(stringResource(R.string.change_working))
                    ChangeViewModel.Work.NONE -> FailureText(talk.failure)
                }
            }
            Ask(talk)
        }
    }
}

/** What is asked most, and a line for everything else. */
@Composable
private fun Ask(talk: ChangeViewModel) {
    val colors = SecretTheme.colors
    val keyboard = LocalSoftwareKeyboardController.current
    val lang = screenLanguage()
    val idle = talk.work == ChangeViewModel.Work.NONE
    val send = {
        keyboard?.hide()
        talk.send(lang)
    }
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf(R.string.change_say_next, R.string.change_say_indoor, R.string.change_say_drop, R.string.change_say_free).forEach {
            val text = stringResource(it)
            Surface(
                onClick = { talk.send(lang, text) },
                enabled = idle,
                shape = RoundedCornerShape(24.dp),
                color = colors.accentSoft,
                contentColor = if (idle) colors.text else colors.textOff,
            ) {
                Text(text, Modifier.padding(horizontal = 14.dp, vertical = 14.dp), style = Lettering.note)
            }
        }
    }
    OutlinedTextField(
        talk.words,
        talk::write,
        Modifier.fillMaxWidth(),
        enabled = idle,
        textStyle = Lettering.body,
        label = { Text(stringResource(R.string.change_hint), style = Lettering.note) },
        maxLines = 3,
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
        keyboardActions = KeyboardActions(onSend = { send() }),
        shape = RoundedCornerShape(14.dp),
    )
    MainButton(stringResource(R.string.change_send), send, Modifier.fillMaxWidth(), enabled = idle && talk.words.isNotBlank(), icon = R.drawable.ic_send)
}

/** @param newest the last line, which a screen reader reads out by itself when it is an answer */
@Composable
private fun Bubble(line: ChangeViewModel.Line, newest: Boolean) {
    val colors = SecretTheme.colors
    val mine = line.role == ChatRole.USER
    Box(Modifier.fillMaxWidth(), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = if (mine) colors.accent else colors.quiet,
            contentColor = if (mine) colors.onAccent else colors.text,
        ) {
            Text(
                line.text,
                Modifier
                    .widthIn(max = 280.dp)
                    .then(if (newest && !mine) Modifier.semantics { liveRegion = LiveRegionMode.Polite } else Modifier)
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                style = Lettering.body,
            )
        }
    }
}

/** @param open it can still be taken. An older one stays to be read */
@Composable
private fun Proposal(change: TripChange, open: Boolean, busy: Boolean, onTake: () -> Unit, onLeave: () -> Unit) {
    val colors = SecretTheme.colors
    val swap = change.action == ChangeAction.SWAP
    PlainCard {
        Text(stringResource(if (swap) R.string.change_swap else R.string.change_drop, change.seq), style = Lettering.cardTitle)
        if (swap) {
            val category = change.category?.let { mysteryTripApp().catalog.category(it, screenLanguage() == "en") }
            // Without a name or a kind there is nothing to say about the place, and nothing is made up.
            Text(
                listOfNotNull(change.name ?: stringResource(R.string.change_secret), category).joinToString(" · "),
                style = Lettering.keyword,
                color = colors.accent,
            )
        }
        if (change.stopsAfter != change.stopsBefore) {
            Change(stringResource(R.string.change_stops, change.stopsBefore, change.stopsAfter), R.drawable.ic_flag)
        }
        val before = change.finishBefore.inSeoul()
        val after = change.finishAfter.inSeoul()
        val finish = if (before == after) stringResource(R.string.change_finish_same, after) else stringResource(R.string.change_finish, before, after)
        Change(finish, R.drawable.ic_clock)
        Change(stringResource(R.string.change_leave_by, change.leaveLastPlaceBy.inSeoul()), R.drawable.ic_home)
        if (change.feeChange != 0) {
            val how = if (change.feeChange > 0) R.string.change_fee_more else R.string.change_fee_less
            Change(stringResource(how, won(abs(change.feeChange))), R.drawable.ic_won)
        }
        if (open) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SideButton(stringResource(R.string.change_no), onLeave, Modifier.weight(1f), enabled = !busy)
                MainButton(stringResource(R.string.change_yes), onTake, Modifier.weight(1f), enabled = !busy)
            }
        }
    }
}

@Composable
private fun Change(text: String, @DrawableRes icon: Int) =
    PicturedText(text, icon, style = Lettering.body, color = SecretTheme.colors.text, tint = SecretTheme.colors.accent)
