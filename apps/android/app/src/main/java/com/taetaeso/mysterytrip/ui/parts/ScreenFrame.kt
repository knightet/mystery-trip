package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Headline, scrolling content, and buttons that stay at the bottom.
 * With a [title] there is also a top bar, which has a back button when [onBack] is given.
 * What is in [top] stays above everything and reaches from side to side.
 */
@Composable
fun ScreenFrame(
    headline: String,
    modifier: Modifier = Modifier,
    title: String? = null,
    onBack: (() -> Unit)? = null,
    note: String? = null,
    top: @Composable () -> Unit = {},
    buttons: @Composable RowScope.() -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = SecretTheme.colors
    Column(
        modifier
            .fillMaxSize()
            .background(colors.background)
            .safeDrawingPadding(),
    ) {
        top()
        if (title != null) TopBar(title, onBack)
        FrameBody(
            headline,
            note,
            Modifier
                .weight(1f)
                .fillMaxWidth(),
            topGap = if (title == null) 24.dp else 8.dp,
            content = content,
        )
        FrameButtons(buttons)
    }
}

/** The part of [ScreenFrame] that scrolls: headline, note and content. For a screen that lays out the rest itself. */
@Composable
fun FrameBody(
    headline: String,
    note: String?,
    modifier: Modifier = Modifier,
    topGap: Dp = 24.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = SecretTheme.colors
    Column(
        modifier
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp)
            .padding(top = topGap, bottom = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column {
            Text(headline, Modifier.semantics { heading() }, style = Lettering.headline, color = colors.text)
            if (note != null) Text(note, style = Lettering.note, color = colors.textSoft)
        }
        content()
    }
}

/** The buttons at the bottom of [ScreenFrame]. */
@Composable
fun FrameButtons(buttons: @Composable RowScope.() -> Unit) = Row(
    Modifier
        .fillMaxWidth()
        .padding(horizontal = 18.dp, vertical = 12.dp),
    horizontalArrangement = Arrangement.spacedBy(8.dp),
    content = buttons,
)

@Composable
private fun TopBar(title: String, onBack: (() -> Unit)?) {
    val colors = SecretTheme.colors
    Box(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 18.dp)
            .heightIn(min = 56.dp),
        contentAlignment = Alignment.Center,
    ) {
        if (onBack != null) {
            Surface(
                onClick = onBack,
                modifier = Modifier
                    .align(Alignment.CenterStart)
                    .size(48.dp)
                    .padding(4.dp),
                shape = CircleShape,
                color = colors.card,
                contentColor = colors.text,
                border = BorderStroke(1.dp, colors.line),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(painterResource(R.drawable.ic_back), stringResource(R.string.back), Modifier.size(20.dp))
                }
            }
        }
        Text(
            title,
            Modifier.padding(horizontal = 56.dp),
            style = Lettering.button,
            color = colors.text,
            textAlign = TextAlign.Center,
        )
    }
}
