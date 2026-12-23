package com.taetaeso.mysterytrip.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * One thing after another, top to bottom: a picture in a circle, joined by a line to the next one.
 *
 * @param last nothing follows, so no line
 * @param lit this is the one to do now
 */
@Composable
fun OnRail(
    @DrawableRes icon: Int,
    last: Boolean,
    modifier: Modifier = Modifier,
    lit: Boolean = false,
    circle: Dp = 36.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = SecretTheme.colors
    Row(
        modifier
            .fillMaxWidth()
            .drawBehind {
                if (last) return@drawBehind
                val x = circle.toPx() / 2
                drawLine(colors.line, Offset(x, circle.toPx()), Offset(x, size.height), strokeWidth = 2.dp.toPx())
            },
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(
            Modifier
                .size(circle)
                .background(if (lit) colors.accent else colors.quiet, CircleShape),
            contentAlignment = Alignment.Center,
        ) { Icon(painterResource(icon), null, Modifier.size(circle * 0.6f), tint = if (lit) colors.onAccent else colors.text) }
        Column(
            Modifier
                .weight(1f)
                .heightIn(min = circle)
                .padding(bottom = if (last) 0.dp else 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterVertically),
            content = content,
        )
    }
}

/** What to do and a line about it. */
@Composable
fun StageText(title: String, note: String?) = Column {
    Text(title, style = Lettering.cardTitle)
    if (note != null) Text(note.emphasized(), style = Lettering.note, color = SecretTheme.colors.textSoft)
}
