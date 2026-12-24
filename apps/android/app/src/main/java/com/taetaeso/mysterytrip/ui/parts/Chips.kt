package com.taetaeso.mysterytrip.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** A small fact, such as a category or how long to stay. */
@Composable
fun FactChip(text: String, modifier: Modifier = Modifier, @DrawableRes icon: Int? = null) {
    val colors = SecretTheme.colors
    Surface(modifier, shape = CircleShape, color = colors.quiet, contentColor = colors.text) {
        Row(
            Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (icon != null) Icon(painterResource(icon), null, Modifier.size(16.dp))
            Text(text, style = Lettering.chip)
        }
    }
}

/** The keyword tags of the next place: all the traveller learns before arriving. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun KeywordTags(tags: List<String>, modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    FlowRow(
        modifier,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        tags.forEach { tag ->
            Surface(shape = CircleShape, color = colors.secret, contentColor = colors.onSecret) {
                Text("#$tag", Modifier.padding(horizontal = 16.dp, vertical = 6.dp), style = Lettering.keyword)
            }
        }
    }
}
