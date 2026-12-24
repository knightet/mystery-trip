package com.taetaeso.mysterytrip.ui.theme

import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.core.view.WindowCompat

private val LocalPalette = staticCompositionLocalOf { Night }

object SecretTheme {
    val colors: Palette
        @Composable @ReadOnlyComposable get() = LocalPalette.current
}

/**
 * Colours follow the stage of the trip, not the dark mode of the phone:
 * pass [Night] before arriving and [Day] after.
 *
 * @param darkTop whether the status bar lies on something dark
 */
@Composable
fun SecretTheme(palette: Palette, darkTop: Boolean = palette.isNight, content: @Composable () -> Unit) {
    val window = LocalActivity.current?.window
    if (window != null) {
        SideEffect {
            WindowCompat.getInsetsController(window, window.decorView).apply {
                isAppearanceLightStatusBars = !darkTop
                isAppearanceLightNavigationBars = !palette.isNight
            }
        }
    }
    MaterialTheme(colorScheme = palette.toMaterial()) {
        CompositionLocalProvider(
            LocalPalette provides palette,
            LocalContentColor provides palette.text,
            LocalTextStyle provides Lettering.body,
            content = content,
        )
    }
}

/** The sky over the whole screen. */
@Composable
fun Modifier.sky(): Modifier = background(Brush.verticalGradient(SecretTheme.colors.sky))

/** So that ready-made Material parts such as the calendar match our own. */
private fun Palette.toMaterial() = (if (isNight) darkColorScheme() else lightColorScheme()).copy(
    primary = accent,
    onPrimary = onAccent,
    primaryContainer = accentSoft,
    onPrimaryContainer = text,
    background = background,
    onBackground = text,
    surface = background,
    onSurface = text,
    onSurfaceVariant = textSoft,
    surfaceContainer = card,
    surfaceContainerHigh = card,
    surfaceContainerHighest = quiet,
    outline = line,
    outlineVariant = line,
    error = warning,
)
