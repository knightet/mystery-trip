package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.map.MapSize
import com.taetaeso.mysterytrip.ui.parts.CardLabel
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.FrameBody
import com.taetaeso.mysterytrip.ui.parts.KeywordTags
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * A place already behind the traveller, to look back at below the map. Only what the server has shown is here, so
 * the places still ahead cannot be reached this way. Nothing can be done any more: the missions are only listed.
 *
 * @param note what the traveller wrote there, kept on the phone
 * @param map the one above the page
 */
@Composable
fun PastPlace(step: TripStep.Revealed, note: String?, model: TripViewModel, map: MapSize) {
    val arrivedAt = step.arrivedAt
    FrameBody(
        headline = step.name,
        note = listOf(
            stringResource(R.string.past_seq, step.seq),
            if (arrivedAt != null) stringResource(R.string.past_arrived, arrivedAt.inSeoul()) else stringResource(R.string.past_skipped),
        ).joinToString(" · "),
        modifier = Modifier.fillMaxSize(),
        topGap = BELOW_BAR,
        aboveGone = map.closed,
        onTop = map::reopen,
    ) {
        KeywordTags(step.tags)
        if (step.missionResult == MissionResult.PASSED) FactChip(stringResource(R.string.past_stamp), icon = R.drawable.ic_check)
        step.alightStop?.let { FactChip(stringResource(R.string.place_alight_stop, it), icon = R.drawable.ic_flag) }
        step.missions.forEach { MissionCard(it, model, open = false) }
        if (note != null) {
            PlainCard {
                CardLabel(stringResource(R.string.past_note), R.drawable.ic_pencil)
                Text(note, style = Lettering.body, color = SecretTheme.colors.textSoft)
            }
        }
    }
}
