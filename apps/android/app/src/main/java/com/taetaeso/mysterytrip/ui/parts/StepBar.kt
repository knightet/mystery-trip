package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * One piece per stop: full once it is behind us, half for the stop we are heading to.
 * [filled] says how many pieces are coloured, for a bar that follows something else; a part of one fills it partly.
 */
@Composable
fun StepBar(total: Int, finished: Int, modifier: Modifier = Modifier, filled: Float = finished + 0.5f) {
    val colors = SecretTheme.colors
    val spoken = stringResource(R.string.step_progress, finished, total)
    Row(
        modifier
            .fillMaxWidth()
            .clearAndSetSemantics { contentDescription = spoken },
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        repeat(total) { index ->
            val part = (filled - index).coerceIn(0f, 1f)
            Box(
                Modifier
                    .weight(1f)
                    .height(5.dp)
                    .clip(CircleShape)
                    .background(colors.line),
            ) {
                Box(
                    Modifier
                        .fillMaxHeight()
                        .fillMaxWidth(part)
                        .background(colors.accent),
                )
            }
        }
    }
}
