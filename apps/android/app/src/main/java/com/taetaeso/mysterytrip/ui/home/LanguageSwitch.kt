package com.taetaeso.mysterytrip.ui.home

import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.Language
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.chosenLanguage
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** Korean or English, for the whole app. The screen is built again in the new language at once. */
@Composable
fun LanguageSwitch(modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    val activity = LocalActivity.current
    val shown = Language.of(screenLanguage())
    val label = stringResource(R.string.home_language)
    Row(
        modifier
            .clip(CircleShape)
            .background(colors.card)
            .border(1.dp, colors.line, CircleShape)
            .selectableGroup()
            .semantics { contentDescription = label },
    ) {
        Language.entries.forEach { language ->
            val selected = language == shown
            Box(
                Modifier
                    .heightIn(min = 48.dp)
                    .clip(CircleShape)
                    .background(if (selected) colors.accent else colors.card)
                    .selectable(selected, role = Role.RadioButton) {
                        if (!selected && activity != null) {
                            activity.chosenLanguage = language
                            activity.recreate()
                        }
                    }
                    .padding(horizontal = 18.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(language.ownName, style = Lettering.chip, color = if (selected) colors.onAccent else colors.textSoft)
            }
        }
    }
}
