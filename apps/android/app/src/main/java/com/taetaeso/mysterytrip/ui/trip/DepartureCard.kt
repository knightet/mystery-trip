package com.taetaeso.mysterytrip.ui.trip

import android.Manifest.permission.ACCESS_COARSE_LOCATION
import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.location.LocationAccess
import com.taetaeso.mysterytrip.location.locationAccess
import com.taetaeso.mysterytrip.location.positions
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.time.Duration.Companion.seconds

/**
 * "Where do you start from?" before the first ride. The place typed, or the phone's location when the traveller
 * presses the button for it, goes to the server once and is not kept: not here, not there.
 */
@Composable
fun DepartureCard(model: TripViewModel) {
    val activity = LocalActivity.current
    val scope = rememberCoroutineScope()
    // Kept by nothing but this screen, on purpose.
    var words by remember { mutableStateOf("") }
    var locating by remember { mutableStateOf(false) }
    var lost by remember { mutableStateOf(false) }
    val busy = model.findingDeparture || locating

    @SuppressLint("MissingPermission") // only called when ALLOWED
    fun fromHere(where: Activity) {
        locating = true
        lost = false
        scope.launch {
            val position = withTimeoutOrNull(LOOK_FOR.seconds) { where.positions().first() }
            locating = false
            if (position == null) lost = true else model.findDeparture(DepartureRouteRequest.here(position.lat, position.lng))
        }
    }

    val ask = rememberLauncherForActivityResult(RequestMultiplePermissions()) {
        activity?.takeIf { it.locationAccess == LocationAccess.ALLOWED }?.let(::fromHere)
    }
    val here = here@{
        val where = activity ?: return@here
        when (where.locationAccess) {
            LocationAccess.ALLOWED -> fromHere(where)
            LocationAccess.NOT_ALLOWED -> ask.launch(arrayOf(ACCESS_FINE_LOCATION, ACCESS_COARSE_LOCATION))
            LocationAccess.SWITCHED_OFF -> where.startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
        }
    }
    val typed = { if (!busy && words.isNotBlank()) model.findDeparture(DepartureRouteRequest.typed(words)) }

    PlainCard {
        Text(stringResource(R.string.departure_title), style = Lettering.cardTitle)
        Text(stringResource(R.string.departure_note), style = Lettering.note, color = SecretTheme.colors.textSoft)
        OutlinedTextField(
            words,
            { words = it.take(DepartureRouteRequest.MAX_QUERY) },
            Modifier.fillMaxWidth(),
            enabled = !busy,
            textStyle = Lettering.body,
            label = { Text(stringResource(R.string.departure_hint), style = Lettering.note) },
            singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { typed() }),
            shape = RoundedCornerShape(14.dp),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SideButton(stringResource(R.string.departure_find), typed, Modifier.weight(1f), enabled = !busy && words.isNotBlank())
            SideButton(stringResource(R.string.departure_here), here, Modifier.weight(1f), enabled = !busy)
        }
        when {
            locating -> Note(stringResource(R.string.departure_locating))
            model.findingDeparture -> Note(stringResource(R.string.departure_finding))
            lost -> Note(stringResource(R.string.departure_lost), warning = true)
        }
        FailureText(model.departureFailure)
        model.departure?.let { Way(it) }
    }
}

@Composable
private fun Way(way: DepartureRoute) {
    if (!way.available) {
        Note(stringResource(way.reasonText()), warning = true)
        return
    }
    // The words left in the box may not be where this way starts.
    Note(way.originName?.let { stringResource(R.string.departure_from, it) } ?: stringResource(R.string.departure_from_here))
    way.leaveBy?.let { Text(stringResource(R.string.departure_leave_by, it.inSeoul()), style = Lettering.cardTitle) }
    way.arriveBy?.let {
        val to = way.toTerminal
        // A trip inside Daejeon goes to its first place, which keeps its name until the traveller is there.
        Note(
            if (to != null) stringResource(R.string.departure_arrive_at, terminal(to), it.inSeoul())
            else stringResource(R.string.departure_arrive_first, it.inSeoul()),
        )
    }
    RouteDetails(way.totalMinutes, way.fare, way.legs, way.attribution)
}

@Composable
private fun Note(text: String, warning: Boolean = false) = Text(
    text,
    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    style = Lettering.note,
    color = if (warning) SecretTheme.colors.warning else SecretTheme.colors.textSoft,
)

/** Why there is no way. Only what the traveller can do something about gets words of its own. */
fun DepartureRoute.reasonText(): Int = when (reason) {
    "ORIGIN_NOT_FOUND" -> R.string.departure_not_found
    "TOO_FAR" -> R.string.departure_too_far
    else -> R.string.departure_unavailable
}

/** How long to wait for the phone to find itself. */
private const val LOOK_FOR = 20
