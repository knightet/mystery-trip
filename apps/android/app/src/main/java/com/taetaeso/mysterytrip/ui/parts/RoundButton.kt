package com.taetaeso.mysterytrip.ui.parts

import androidx.annotation.DrawableRes
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.launch

/** Looks 40dp, can be pressed on 48dp. */
@Composable
fun RoundButton(@DrawableRes icon: Int, spoken: String, onClick: () -> Unit, modifier: Modifier = Modifier, shadow: Dp = 0.dp) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onClick,
        modifier = modifier
            .size(48.dp)
            .padding(4.dp),
        shape = CircleShape,
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
        shadowElevation = shadow,
    ) {
        Box(contentAlignment = Alignment.Center) { Icon(painterResource(icon), spoken, Modifier.size(20.dp)) }
    }
}

/**
 * Leads back to the top of a long page, from the bottom right corner of the box around it. Only there once the page
 * has been scrolled a good way down. It lies on whatever is there.
 *
 * @param aboveGone something above the page, such as a map, made room for it. Then the top is far away already
 * @param onTop what else belongs to going back to the top
 */
@Composable
fun BoxScope.ToTopButton(scroll: ScrollState, aboveGone: Boolean = false, onTop: suspend () -> Unit = {}) {
    val far = with(LocalDensity.current) { FarDown.roundToPx() }
    val down by remember(scroll, far) { derivedStateOf { scroll.value > far } }
    val scope = rememberCoroutineScope()
    AnimatedVisibility(down || aboveGone, Modifier.align(Alignment.BottomEnd), enter = fadeIn(), exit = fadeOut()) {
        RoundButton(
            R.drawable.ic_ahead,
            stringResource(R.string.to_top),
            {
                scope.launch { onTop() }
                scope.launch { scroll.animateScrollTo(0) }
            },
            Modifier.padding(end = 14.dp, bottom = 8.dp),
            shadow = 4.dp,
        )
    }
}

private val FarDown = 240.dp
