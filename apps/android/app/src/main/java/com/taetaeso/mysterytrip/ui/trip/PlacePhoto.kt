package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlin.math.roundToInt

/** The photo at [url], once it is there. Null without one. */
@Composable
internal fun placePhoto(url: String?): ImageBitmap? {
    val photos = mysteryTripApp().placePhotos
    val photo by produceState(url?.let(photos::known), url) { value = url?.let { photos.fetch(it) } }
    return photo
}

/**
 * The place itself across the top of the page, behind everything on it, and the usual colours until [photo] is there.
 * Dark at the top for the status bar and at the bottom for the name. The name moves up when the page is scrolled, so
 * the further it has been [scrolled], in pixels, the darker the whole photo.
 */
@Composable
internal fun Modifier.photoBehind(photo: ImageBitmap?, height: Dp, scrolled: () -> Int): Modifier {
    val colors = SecretTheme.colors
    val shown by animateFloatAsState(if (photo == null) 0f else 1f, label = "photo")
    return drawBehind {
        val area = Size(size.width, height.toPx())
        drawRect(Brush.verticalGradient(listOf(colors.secret, colors.text), endY = area.height), size = area)
        if (photo == null) return@drawBehind
        val part = cropOf(IntSize(photo.width, photo.height), area)
        drawImage(
            photo,
            srcOffset = IntOffset((photo.width - part.width) / 2, (photo.height - part.height) / 2),
            srcSize = part,
            dstSize = IntSize(area.width.roundToInt(), area.height.roundToInt()),
            alpha = shown,
        )
        val shade = Brush.verticalGradient(
            0f to colors.text.copy(alpha = 0.55f),
            0.25f to colors.text.copy(alpha = 0f),
            0.4f to colors.text.copy(alpha = 0f),
            0.65f to colors.text.copy(alpha = 0.6f),
            0.8f to colors.text.copy(alpha = 0.8f),
            1f to colors.text.copy(alpha = 0.92f),
            endY = area.height,
        )
        drawRect(shade, size = area, alpha = shown)
        val away = (scrolled() / (area.height / 3)).coerceIn(0f, 1f)
        drawRect(colors.text, size = area, alpha = 0.7f * away * shown)
    }
}

/** How much of a [photo] to show so that it fills [area] without being stretched. */
internal fun cropOf(photo: IntSize, area: Size): IntSize {
    val scale = maxOf(area.width / photo.width, area.height / photo.height)
    return IntSize(
        (area.width / scale).roundToInt().coerceIn(1, photo.width),
        (area.height / scale).roundToInt().coerceIn(1, photo.height),
    )
}
