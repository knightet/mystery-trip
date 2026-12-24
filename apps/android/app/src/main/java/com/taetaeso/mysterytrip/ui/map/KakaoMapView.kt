package com.taetaeso.mysterytrip.ui.map

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.node.ModifierNodeElement
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.createBitmap
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.kakao.vectormap.GestureType
import com.kakao.vectormap.KakaoMap
import com.kakao.vectormap.KakaoMapReadyCallback
import com.kakao.vectormap.LatLng
import com.kakao.vectormap.MapLifeCycleCallback
import com.kakao.vectormap.MapView
import com.kakao.vectormap.camera.CameraAnimation
import com.kakao.vectormap.camera.CameraPosition
import com.kakao.vectormap.camera.CameraUpdate
import com.kakao.vectormap.camera.CameraUpdateFactory
import com.kakao.vectormap.label.LabelLayerOptions
import com.kakao.vectormap.label.LabelOptions
import com.kakao.vectormap.label.LabelStyle
import com.kakao.vectormap.label.LabelStyles
import com.kakao.vectormap.label.LabelTextBuilder
import com.kakao.vectormap.route.RouteLineOptions
import com.kakao.vectormap.route.RouteLineSegment
import com.kakao.vectormap.route.RouteLineStyle
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.ui.theme.Destination
import com.taetaeso.mysterytrip.ui.theme.Palette
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.theme.WhereIAm
import kotlin.math.abs
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay

/**
 * The only file that talks to the Kakao SDK. Compose it only after the SDK has started.
 *
 * @param follow keeps [here] in the middle, close up, until the traveller moves the map
 * @param facing while following, the map turns so that this way, in degrees from north, points up
 */
@Composable
internal fun KakaoMapView(
    pins: List<Pin>,
    lines: Lines,
    shopNames: Boolean,
    here: Position?,
    onBroken: () -> Unit,
    modifier: Modifier = Modifier,
    follow: Boolean = false,
    facing: Double? = null,
) {
    val context = LocalContext.current
    val colors = SecretTheme.colors
    val beside = with(LocalDensity.current) { BUTTON_DP.dp.roundToPx() }
    val broken by rememberUpdatedState(onBroken)
    var map by remember { mutableStateOf<KakaoMap?>(null) }
    var size by remember { mutableStateOf(IntSize.Zero) }
    // Whoever looks around on the map is not to be pulled back by a change of its size.
    var lookingAround by remember { mutableStateOf(false) }
    val led = here.takeIf { follow }
    var turned by remember { mutableDoubleStateOf(0.0) }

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
                    override fun getPosition(): LatLng = led?.let { LatLng.from(it.lat, it.lng) } ?: seen(pins, lines).first().position()
                    override fun getZoomLevel(): Int = if (led == null) CLOSE else ON_FOOT

                    override fun onMapReady(ready: KakaoMap) {
                        ready.isPoiClickable = false
                        ready.isPoiVisible = shopNames
                        // Keeps the pins out from under the buttons.
                        ready.setPadding(0, 0, beside, 0)
                        // North stays up, or there would be no way back to it. Only following turns the map.
                        ready.setGestureEnable(GestureType.Rotate, false)
                        ready.setGestureEnable(GestureType.Tilt, false)
                        ready.setOnCameraMoveEndListener { _, _, by -> if (by != GestureType.Unknown) lookingAround = true }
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
    LaunchedEffect(map, pins, lines) {
        lookingAround = false
        map?.show(pins, lines, context, colors)
        if (led == null) map?.showAll(pins, lines, context)
    }
    LaunchedEffect(map, here) { map?.showMe(here, context) }
    LaunchedEffect(size) {
        delay(SETTLED) // it is still being pulled larger or smaller
        if (!lookingAround && led == null) map?.showAll(pins, lines, context)
    }
    LaunchedEffect(map, led, lookingAround, facing) {
        if (led != null && !lookingAround) {
            // One move for both: a second one would stop the first, and the map would turn without coming along.
            // The map turns the other way round from a compass, and takes no notice of an angle below zero.
            val turn = (360 - (facing ?: 0.0)).mod(360.0)
            val ahead = CameraPosition.Builder()
                .setPosition(LatLng.from(led.lat, led.lng))
                .setZoomLevel(ON_FOOT)
                .setRotationAngle(Math.toRadians(turn))
            val move = CameraUpdateFactory.newCameraPosition(CameraPosition.from(ahead))
            // Past north the angle starts over, and a glide would spin the map all the way round.
            if (abs(turn - turned) > 180) map?.moveCamera(move) else map?.moveCamera(move, CameraAnimation.from(GLIDE))
            turned = turn
        }
    }
    Box(modifier.then(EndWithScreen(view))) {
        AndroidView(
            factory = { view },
            Modifier
                .fillMaxSize()
                .onSizeChanged { size = it },
        )
        // At the top, away from the Kakao logo.
        Column(
            Modifier
                .align(Alignment.TopEnd)
                .padding(4.dp),
        ) {
            fun look(update: CameraUpdate) {
                lookingAround = true
                map?.moveCamera(update, CameraAnimation.from(GLIDE))
            }
            MapButton(R.drawable.ic_plus, stringResource(R.string.map_closer)) { look(CameraUpdateFactory.zoomIn()) }
            MapButton(R.drawable.ic_minus, stringResource(R.string.map_farther)) { look(CameraUpdateFactory.zoomOut()) }
            if (lookingAround) {
                if (follow) MapButton(R.drawable.ic_here, stringResource(R.string.map_follow)) { lookingAround = false }
                else MapButton(R.drawable.ic_whole, stringResource(R.string.map_whole)) {
                    lookingAround = false
                    map?.showAll(pins, lines, context)
                }
            }
        }
    }
}

/**
 * Ends the map when its screen goes away. The SDK does so by itself only when the whole app closes: until then a map
 * left behind keeps its threads and its memory. It has to happen here, before the view is taken off the window:
 * ended later, as in onRelease or onDispose, the map no longer gives its memory back.
 */
private data class EndWithScreen(val view: MapView) : ModifierNodeElement<EndWithScreenNode>() {
    override fun create() = EndWithScreenNode(view)

    override fun update(node: EndWithScreenNode) {
        node.view = view
    }
}

private class EndWithScreenNode(var view: MapView) : Modifier.Node() {
    override fun onDetach() = view.finish()
}

@Composable
private fun MapButton(@DrawableRes icon: Int, name: String, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onClick,
        modifier = Modifier
            .size(BUTTON_DP.dp)
            .padding(4.dp),
        shape = CircleShape,
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Box(contentAlignment = Alignment.Center) { Icon(painterResource(icon), name, Modifier.size(20.dp)) }
    }
}

private const val CLOSE = 15
private const val ON_FOOT = 17
private const val PIN_DP = 30
private const val GOAL_TALL = 1.35f
/** The pin for where to go stands on its spot, so it needs its whole height above it. */
private const val ROOM_DP = PIN_DP * GOAL_TALL + 6
private const val NAME_DP = 13
private const val ME_DP = 20
private const val ME = "me"
private const val BUTTON_DP = 48
private const val LINE_DP = 4
private const val EDGE_DP = 1.5f
private const val GLIDE = 200
/** As a part of the width and the height of all there is to see. */
private const val ROOM_BESIDE = 0.15
private const val ROOM_BELOW = 0.25
private val SETTLED = 120.milliseconds

private fun Way.ends(): List<LatLng> = listOf(LatLng.from(fromLat, fromLng), LatLng.from(toLat, toLng))

private fun Pin.position(): LatLng = LatLng.from(lat, lng)

private fun Spot.position(): LatLng = LatLng.from(lat, lng)

/** Everything that has to fit on the map, with room around the name below a pin. */
private fun seen(pins: List<Pin>, lines: Lines): List<Spot> {
    val spots = pins.map { Spot(it.lat, it.lng) } + lines.walked.flatten() + lines.ahead.flatMap { it.spots } +
        listOfNotNull(lines.dotted?.let { Spot(it.toLat, it.toLng) })
    if (spots.isEmpty()) return spots
    val beside = (spots.maxOf { it.lng } - spots.minOf { it.lng }) * ROOM_BESIDE
    val below = (spots.maxOf { it.lat } - spots.minOf { it.lat }) * ROOM_BELOW
    return spots + pins.filter { it.ahead }.flatMap { listOf(Spot(it.lat - below, it.lng - beside), Spot(it.lat, it.lng + beside)) }
}

private fun KakaoMap.show(pins: List<Pin>, lines: Lines, context: Context, colors: Palette) {
    val density = context.resources.displayMetrics.density

    routeLineManager?.layer?.run {
        removeAll()
        // What lies behind steps back once there is somewhere to go.
        val behind = if (lines.ahead.isEmpty() && lines.dotted == null) colors.secret else colors.textOff
        val style = RouteLineStyle.from(LINE_DP * density, behind.toArgb())
        lines.walked.forEach { piece -> addRouteLine(RouteLineOptions.from(RouteLineSegment.from(piece.map { it.position() }, style))) }
        lines.order.flatMap { it.dashes(pins) }.forEach { addRouteLine(RouteLineOptions.from(RouteLineSegment.from(it.ends(), style))) }
        // The edge keeps what is ahead apart from the line already walked, when it leads back along it.
        fun edged(color: Color) = RouteLineStyle.from(LINE_DP * density, color.toArgb(), EDGE_DP * density, Color.White.toArgb())
        lines.ahead.forEach { stretch ->
            val edge = edged(if (stretch.onFoot) colors.accent else colors.secret)
            addRouteLine(RouteLineOptions.from(RouteLineSegment.from(stretch.spots.map { it.position() }, edge)))
        }
        lines.dotted?.dashes(pins)?.forEach { dash ->
            addRouteLine(RouteLineOptions.from(RouteLineSegment.from(dash.ends(), edged(colors.secret))))
        }
    }
    labelManager?.layer?.run {
        removeAll()
        pins.forEach { pin ->
            val size = (PIN_DP * density).toInt()
            // The picture already has the size of this screen.
            val style = if (pin.ahead) goalStyle(pin.seq.toString(), context, size)
            else LabelStyle.from(drawPin(pin.seq, if (pin.visited) colors.secret else colors.textOff, context, size))
                .setApplyDpScale(false).setAnchorPoint(0.5f, 0.5f)
            val label = LabelOptions.from(pin.position()).setClickable(false)
            if (pin.ahead) {
                style.setTextStyles((NAME_DP * density).toInt(), Color.Black.toArgb(), (EDGE_DP * density).toInt(), Color.White.toArgb())
                label.setTexts(LabelTextBuilder().apply { pin.nameLines.forEach { addTextLine(it, 0) } })
            }
            addLabel(label.setStyles(LabelStyles.from(style)))
        }
        lines.bareGoal(pins)?.let { goal ->
            val style = goalStyle(null, context, (PIN_DP * density).toInt())
            addLabel(LabelOptions.from(goal.position()).setClickable(false).setStyles(LabelStyles.from(style)))
        }
    }
}

/** The dot moves on its own layer, so that neither the pins nor the camera stir. */
private fun KakaoMap.showMe(here: Position?, context: Context) {
    val labels = labelManager ?: return
    val layer = labels.getLayer(ME) ?: labels.addLayer(LabelLayerOptions.from(ME)) ?: return
    if (here == null) return layer.removeAll()
    val spot = LatLng.from(here.lat, here.lng)
    val dot = layer.getLabel(ME)
    if (dot != null) return dot.moveTo(spot)
    val size = (ME_DP * context.resources.displayMetrics.density).toInt()
    val style = LabelStyle.from(drawMe(size)).setApplyDpScale(false).setAnchorPoint(0.5f, 0.5f)
    layer.addLabel(LabelOptions.from(ME, spot).setStyles(LabelStyles.from(style)).setClickable(false))
}

/** The blue dot people know from other maps. */
private fun drawMe(size: Int): Bitmap = createBitmap(size, size).also { picture ->
    val canvas = Canvas(picture)
    val middle = size / 2f
    val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    paint.color = Color.White.toArgb()
    canvas.drawCircle(middle, middle, middle, paint)
    paint.color = WhereIAm.toArgb()
    canvas.drawCircle(middle, middle, middle * 0.72f, paint)
}

/** Moves the map so that the pins and the way fit on it. */
private fun KakaoMap.showAll(pins: List<Pin>, lines: Lines, context: Context) {
    val density = context.resources.displayMetrics.density
    val points = seen(pins, lines).map { it.position() }
    moveCamera(
        if (points.size == 1) CameraUpdateFactory.newCenterPosition(points.first(), CLOSE)
        else CameraUpdateFactory.fitMapPoints(points.toTypedArray(), (ROOM_DP * density).toInt(), CLOSE),
    )
}

/** The point of the pin stands on the spot. */
private fun goalStyle(digit: String?, context: Context, size: Int): LabelStyle =
    LabelStyle.from(drawGoal(digit, context, size)).setApplyDpScale(false).setAnchorPoint(0.5f, 1f)

/** The red pin people know from other maps, with [digit] in it or a white dot. */
private fun drawGoal(digit: String?, context: Context, size: Int): Bitmap = createBitmap(size, (size * GOAL_TALL).toInt()).also { picture ->
    val canvas = Canvas(picture)
    val middle = size / 2f
    val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    fun drop(radius: Float, color: Color) {
        paint.color = color.toArgb()
        val tip = picture.height - (middle - radius) * 1.6f
        canvas.drawPath(
            Path().apply {
                moveTo(middle - radius * 0.85f, middle + radius * 0.53f)
                lineTo(middle, tip)
                lineTo(middle + radius * 0.85f, middle + radius * 0.53f)
                close()
            },
            paint,
        )
        canvas.drawCircle(middle, middle, radius, paint)
    }
    drop(middle, Color.White)
    drop(middle * 0.87f, Destination)
    paint.color = Color.White.toArgb()
    if (digit == null) canvas.drawCircle(middle, middle, middle * 0.32f, paint) else canvas.drawDigit(digit, context, size, paint)
}

private fun Canvas.drawDigit(digit: String, context: Context, size: Int, paint: Paint) {
    paint.textAlign = Paint.Align.CENTER
    paint.textSize = size * 0.5f
    paint.typeface = ResourcesCompat.getFont(context, R.font.pretendard_bold)
    drawText(digit, size / 2f, size / 2f - (paint.ascent() + paint.descent()) / 2, paint)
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
    canvas.drawDigit(seq.toString(), context, size, paint)
}
