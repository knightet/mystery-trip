package com.taetaeso.mysterytrip.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** The title of a part of a page, with a picture to find it by. */
@Composable
fun SectionTitle(text: String, @DrawableRes icon: Int, modifier: Modifier = Modifier) = Row(
    modifier.padding(top = 8.dp),
    horizontalArrangement = Arrangement.spacedBy(8.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    Icon(painterResource(icon), null, Modifier.size(20.dp), tint = SecretTheme.colors.accent)
    Text(text, Modifier.semantics { heading() }, style = Lettering.cardTitle, color = SecretTheme.colors.text)
}

/** What a card is about, small, at its top. */
@Composable
fun CardLabel(text: String, @DrawableRes icon: Int) = PicturedText(
    text, icon, style = Lettering.chip, color = SecretTheme.colors.accent, tint = SecretTheme.colors.accent,
)

/** A line of text, see [emphasized], with a picture of what it is about before it. */
@Composable
fun PicturedText(
    text: String,
    @DrawableRes icon: Int,
    modifier: Modifier = Modifier,
    style: TextStyle = Lettering.note,
    color: Color = SecretTheme.colors.textSoft,
    tint: Color = color,
) = Row(modifier, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
    // As tall as the first line, so that it stays beside that one with any size of letters.
    val line = with(LocalDensity.current) { (style.fontSize * LINE).toDp() }
    Box(Modifier.size(16.dp, line), contentAlignment = Alignment.Center) {
        Icon(painterResource(icon), null, Modifier.size(16.dp), tint = tint)
    }
    Text(text.emphasized(), style = style, color = color)
}

/** The height of the first line, in letters. The space that [Lettering] puts between lines is not above it. */
private const val LINE = 1.2f

/** A picture on a tile of its own, at the start of a card. */
@Composable
fun IconTile(@DrawableRes icon: Int, size: Dp = 38.dp, tint: Color = Color.Unspecified) = Box(
    Modifier
        .size(size)
        .background(SecretTheme.colors.accentSoft, RoundedCornerShape(12.dp)),
    contentAlignment = Alignment.Center,
) { Icon(painterResource(icon), null, Modifier.size(size * 0.55f), tint = tint.takeOrElse { SecretTheme.colors.accent }) }

/** A line that a screen reader reads out when it changes. */
@Composable
fun Note(text: String, warning: Boolean = false, @DrawableRes icon: Int? = if (warning) R.drawable.ic_warning else null) {
    val color = if (warning) SecretTheme.colors.warning else SecretTheme.colors.textSoft
    val spoken = Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }
    if (icon == null) Text(text.emphasized(), spoken, style = Lettering.note, color = color)
    else PicturedText(text, icon, spoken, color = color)
}
