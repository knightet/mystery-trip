package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.scaleIn
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.Mission
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.MissionType
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripViewModel.Work
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest

/** @param open whether it can still be done; the server takes one mission per place */
@Composable
fun MissionCard(mission: Mission, model: TripViewModel, open: Boolean) {
    val colors = SecretTheme.colors
    val verdict = model.verdict?.takeIf { it.missionId == mission.missionId }
    val idle = model.work == Work.NONE
    val sent = model.sent == mission.missionId
    val unreadable = sent && model.photoUnreadable
    val failure = model.failure.takeIf { sent }

    PlainCard {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier
                    .size(44.dp)
                    .background(colors.accentSoft, RoundedCornerShape(12.dp)),
                contentAlignment = Alignment.Center,
            ) { Icon(painterResource(mission.type.icon()), null, Modifier.size(24.dp), tint = colors.accent) }
            Column(Modifier.weight(1f)) {
                Text(stringResource(mission.type.title()), style = Lettering.cardTitle)
                Text(mission.prompt, style = Lettering.body, color = colors.textSoft)
            }
            AnimatedVisibility(
                visible = verdict?.result == MissionResult.PASSED,
                enter = scaleIn(spring(Spring.DampingRatioMediumBouncy, Spring.StiffnessMediumLow), initialScale = 2.5f),
            ) {
                Box(
                    Modifier
                        .size(40.dp)
                        .background(colors.accent, CircleShape),
                    contentAlignment = Alignment.Center,
                ) { Icon(painterResource(R.drawable.ic_check), null, tint = colors.onAccent) }
            }
        }

        if (open) {
            when (mission.type) {
                MissionType.PHOTO -> {
                    if (model.takesPhotos) PhotoInput(enabled = idle) { read -> model.sendPhoto(mission, read) }
                    val note = if (model.takesPhotos) R.string.photo_not_kept else R.string.photo_not_yet
                    Text(stringResource(note), style = Lettering.chip, color = colors.textSoft)
                }
                MissionType.FIND -> DoneButton(R.string.find_done, idle) { model.done(mission) }
                MissionType.BUY_OR_TRY -> DoneButton(R.string.buy_done, idle) { model.done(mission) }
                MissionType.QUIZ -> LineInput(R.string.quiz_answer, idle) { model.answer(mission, it) }
                MissionType.NOTE -> LineInput(R.string.note_line, idle) { model.write(mission, it) }
                MissionType.GAME -> LineInput(R.string.game_winner, idle) { model.write(mission, it) }
            }
        }

        val news = when {
            model.work == Work.SENDING && sent -> stringResource(R.string.mission_checking)
            verdict?.result == MissionResult.PASSED -> stringResource(R.string.mission_passed)
            verdict?.result == MissionResult.FAILED ->
                stringResource(if (open) R.string.mission_failed else R.string.mission_missed)
            unreadable -> stringResource(R.string.photo_unreadable)
            else -> null
        }
        if (news != null) {
            Text(
                listOfNotNull(news, verdict?.explanation).joinToString("\n"),
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = Lettering.cardTitle,
                color = if (verdict?.result == MissionResult.FAILED || unreadable) colors.warning else colors.accent,
            )
        }
        if (failure != null) {
            // It comes in below the buttons, where the card may already have left the screen.
            val seen = remember { BringIntoViewRequester() }
            LaunchedEffect(failure) { seen.bringIntoView() }
            Box(Modifier.bringIntoViewRequester(seen)) { FailureText(failure) }
        }
    }
}

@Composable
private fun DoneButton(text: Int, enabled: Boolean, onClick: () -> Unit) =
    SideButton(stringResource(text), onClick, Modifier.fillMaxWidth(), enabled = enabled)

@Composable
private fun LineInput(hint: Int, enabled: Boolean, onSend: (String) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    val ready = enabled && text.isNotBlank()
    val send = { if (ready) onSend(text.trim()) }
    var writing by remember { mutableStateOf(false) }
    val button = remember { BringIntoViewRequester() }
    val keyboard = WindowInsets.ime
    val density = LocalDensity.current
    // The keyboard brings the line above itself, but would cover the button that sends it.
    LaunchedEffect(writing) {
        if (writing) snapshotFlow { keyboard.getBottom(density) }.collectLatest {
            delay(KEYBOARD_MOVES)
            button.bringIntoView()
        }
    }
    OutlinedTextField(
        text,
        { text = it.take(MAX_LINE) },
        Modifier
            .fillMaxWidth()
            .onFocusChanged { writing = it.isFocused },
        enabled = enabled,
        textStyle = Lettering.body,
        label = { Text(stringResource(hint), style = Lettering.note) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
        keyboardActions = KeyboardActions(onSend = { send() }),
        shape = RoundedCornerShape(14.dp),
    )
    val sender = Modifier
        .fillMaxWidth()
        .bringIntoViewRequester(button)
    if (ready) MainButton(stringResource(R.string.ok), send, sender) else SideButton(stringResource(R.string.ok), send, sender, enabled = false)
}

/** The keyboard has come to rest when its height has not changed for this long. */
private val KEYBOARD_MOVES = 100.milliseconds

private const val MAX_LINE = 100

private fun MissionType.icon() = when (this) {
    MissionType.PHOTO -> R.drawable.ic_camera
    MissionType.FIND -> R.drawable.ic_find
    MissionType.QUIZ -> R.drawable.ic_quiz
    MissionType.BUY_OR_TRY -> R.drawable.ic_bag
    MissionType.NOTE -> R.drawable.ic_pencil
    MissionType.GAME -> R.drawable.ic_trophy
}

private fun MissionType.title() = when (this) {
    MissionType.PHOTO -> R.string.mission_photo
    MissionType.FIND -> R.string.mission_find
    MissionType.QUIZ -> R.string.mission_quiz
    MissionType.BUY_OR_TRY -> R.string.mission_buy
    MissionType.NOTE -> R.string.mission_note
    MissionType.GAME -> R.string.mission_game
}
