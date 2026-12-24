package com.taetaeso.mysterytrip.ui.courses

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.animation.Crossfade
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.parts.CardLabel
import com.taetaeso.mysterytrip.ui.parts.IconTile
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.delay
import kotlin.time.Duration.Companion.seconds

private class Tip(@DrawableRes val icon: Int, @StringRes val text: Int)

/** To add a tip, add its text to both strings.xml and a line here. */
private val Tips = listOf(
    Tip(R.drawable.ic_hat, R.string.tip_hats),
    Tip(R.drawable.ic_redraw, R.string.tip_redraw),
    Tip(R.drawable.ic_ticket, R.string.tip_tickets),
    Tip(R.drawable.ic_here, R.string.tip_location),
    Tip(R.drawable.ic_voice, R.string.tip_guide),
    Tip(R.drawable.ic_flag, R.string.tip_mission),
    Tip(R.drawable.ic_chat, R.string.tip_change),
    Tip(R.drawable.ic_bell, R.string.tip_alert),
    Tip(R.drawable.ic_turn_back, R.string.tip_past),
)

/** One tip after the other on how to use the app, below [ShufflingHats]. A tap goes on to the next one. */
@Composable
fun WaitingTips(modifier: Modifier = Modifier) {
    // Not always from the first one, or a short wait would never get to the others.
    var shown by rememberSaveable { mutableIntStateOf(Tips.indices.random()) }
    val next = { shown = (shown + 1) % Tips.size }
    LaunchedEffect(shown) {
        delay(TIP_STAYS)
        next()
    }

    PlainCard(
        modifier
            .clip(RoundedCornerShape(20.dp))
            .clickable(onClickLabel = stringResource(R.string.tip_next), onClick = next),
    ) {
        CardLabel(stringResource(R.string.tip_title), R.drawable.ic_quiz)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Crossfade(shown, Modifier.weight(1f), label = "tip") { index ->
                val tip = Tips[index]
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconTile(tip.icon)
                    // Always room for two lines, so that the card keeps its height.
                    Text(stringResource(tip.text).emphasized(), Modifier.weight(1f), style = Lettering.body, minLines = 2)
                }
            }
            Icon(painterResource(R.drawable.ic_next), null, Modifier.size(20.dp), tint = SecretTheme.colors.accent)
        }
    }
}

/** Long enough to read two lines without hurry. */
private val TIP_STAYS = 6.seconds
