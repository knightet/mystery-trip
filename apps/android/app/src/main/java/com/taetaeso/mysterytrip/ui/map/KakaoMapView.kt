package com.taetaeso.mysterytrip.ui.map

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.createBitmap
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.kakao.vectormap.KakaoMap
import com.kakao.vectormap.KakaoMapReadyCallback
import com.kakao.vectormap.LatLng
import com.kakao.vectormap.MapLifeCycleCallback
import com.kakao.vectormap.MapView
import com.kakao.vectormap.camera.CameraUpdateFactory
import com.kakao.vectormap.label.LabelOptions
import com.kakao.vectormap.label.LabelStyle
import com.kakao.vectormap.label.LabelStyles
import com.kakao.vectormap.route.RouteLineOptions
import com.kakao.vectormap.route.RouteLineSegment
import com.kakao.vectormap.route.RouteLineStyle
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** The only file that talks to the Kakao SDK. Compose it only after the SDK has started. */
@Composable
internal fun KakaoMapView(
    pins: List<Pin>,
    way: Way?,
    shopNames: Boolean,
    onBroken: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val colors = SecretTheme.colors
    val broken by rememberUpdatedState(onBroken)
    var map by remember { mutableStateOf<KakaoMap?>(null) }

    val view = remember {
        MapView(context).apply {
            start(
                object : MapLifeCycleCallback() {
                    override fun onMapDestroy() {
                        map = null
                    }

                    override fun onMapError(error: Exception) = broken()
                },
                object : KakaoMapReadyCallback() {
                    // Without these the map opens over Seoul first.
                    override fun getPosition(): LatLng = pins.first().position()
                    override fun getZoomLevel(): Int = CLOSE

                    override fun onMapReady(ready: KakaoMap) {
                        ready.isPoiClickable = false
                        ready.isPoiVisible = shopNames
                        map = ready
                    }
                },
            )
        }
    }
    LifecycleResumeEffect(view) {
        view.resume()
        onPauseOrDispose { view.pause() }
    }
    LaunchedEffect(map, pins, way) {
        map?.show(pins, way, context, visited = colors.secret, passedBy = colors.textOff)
    }
    AndroidView(factory = { view }, modifier)
}

private const val CLOSE = 15
private const val PIN_DP = 30
private const val LINE_DP = 4

private const val DASHES = 12

private fun Way.dashes(): List<List<LatLng>> {
    fun at(part: Double) = LatLng.from(fromLat + (toLat - fromLat) * part, fromLng + (toLng - fromLng) * part)
    val pieces = 2.0 * DASHES - 1
    return List(DASHES) { listOf(at(2 * it / pieces), at((2 * it + 1) / pieces)) }
}

private fun Pin.position(): LatLng = LatLng.from(lat, lng)

private fun KakaoMap.show(pins: List<Pin>, way: Way?, context: Context, visited: Color, passedBy: Color) {
    val density = context.resources.displayMetrics.density

    routeLineManager?.layer?.run {
        removeAll()
        val walked = pins.filter { it.visited }.map { it.position() }
        if (walked.size > 1) {
            val style = RouteLineStyle.from(LINE_DP * density, visited.toArgb())
            addRouteLine(RouteLineOptions.from(RouteLineSegment.from(walked, style)))
        }
        way?.dashes()?.forEach { dash ->
            val style = RouteLineStyle.from(LINE_DP * density, visited.toArgb())
            addRouteLine(RouteLineOptions.from(RouteLineSegment.from(dash, style)))
        }
    }
    labelManager?.layer?.run {
        removeAll()
        pins.forEach { pin ->
            val picture = drawPin(pin.seq, if (pin.visited) visited else passedBy, context, (PIN_DP * density).toInt())
            // The picture already has the size of this screen.
            val style = LabelStyle.from(picture).setApplyDpScale(false).setAnchorPoint(0.5f, 0.5f)
            addLabel(LabelOptions.from(pin.position()).setStyles(LabelStyles.from(style)).setClickable(false))
        }
    }
    val points = pins.map { it.position() } + listOfNotNull(way?.let { LatLng.from(it.toLat, it.toLng) })
    moveCamera(
        if (points.size == 1) CameraUpdateFactory.newCenterPosition(points.first(), CLOSE)
        else CameraUpdateFactory.fitMapPoints(points.toTypedArray(), (PIN_DP * density).toInt(), CLOSE),
    )
}

/** A round marker with the order of the place in it. */
private fun drawPin(seq: Int, color: Color, context: Context, size: Int): Bitmap = createBitmap(size, size).also { picture ->
    val canvas = Canvas(picture)
    val middle = size / 2f
    val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    paint.color = Color.White.toArgb()
    canvas.drawCircle(middle, middle, middle, paint)
    paint.color = color.toArgb()
    canvas.drawCircle(middle, middle, middle * 0.87f, paint)
    paint.color = Color.White.toArgb()
    paint.textAlign = Paint.Align.CENTER
    paint.textSize = size * 0.5f
    paint.typeface = ResourcesCompat.getFont(context, R.font.pretendard_bold)
    canvas.drawText(seq.toString(), middle, middle - (paint.ascent() + paint.descent()) / 2, paint)
}
