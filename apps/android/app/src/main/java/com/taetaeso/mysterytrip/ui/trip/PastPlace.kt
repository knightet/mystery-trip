package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.MissionResult
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.FrameBody
import com.taetaeso.mysterytrip.ui.parts.KeywordTags
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * A place already behind the traveller, to look back at below the map. Only what the server has shown is here, so
 * the places still ahead cannot be reached this way. Nothing can be done any more: the missions are only listed.
 *
 * @param note what the traveller wrote there, kept on the phone
 */
@Composable
fun PastPlace(step: TripStep.Revealed, note: String?, model: TripViewModel, onBack: () -> Unit) {
    val arrivedAt = step.arrivedAt
    FrameBody(
        headline = step.name,
        note = listOf(
            stringResource(R.string.past_seq, step.seq),
            if (arrivedAt != null) stringResource(R.string.past_arrived, arrivedAt.inSeoul()) else stringResource(R.string.past_skipped),
        ).joinToString(" · "),
        modifier = Modifier.fillMaxSize(),
        topGap = BELOW_BAR,
    ) {
        KeywordTags(step.tags)
        if (step.missionResult == MissionResult.PASSED) FactChip(stringResource(R.string.past_stamp))
        step.alightStop?.let { FactChip(stringResource(R.string.place_alight_stop, it)) }
        step.missions.forEach { MissionCard(it, model, open = false) }
        if (note != null) {
            PlainCard {
                Text(stringResource(R.string.past_note), style = Lettering.cardTitle)
                Text(note, style = Lettering.body, color = SecretTheme.colors.textSoft)
            }
        }
        SideButton(stringResource(R.string.past_back), onBack, Modifier.fillMaxWidth())
    }
}
