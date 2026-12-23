package com.taetaeso.mysterytrip.ui.trip

import android.Manifest.permission.ACCESS_COARSE_LOCATION
import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.SystemClock
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.location.LocationAccess
import com.taetaeso.mysterytrip.location.locationAccess
import com.taetaeso.mysterytrip.location.positions
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * Opens the place by itself when the traveller gets there. It looks only while this is on the screen, and
 * the button does the same for anyone who would rather not share a location.
 */
@SuppressLint("MissingPermission") // ALLOWED means that it is there
@Composable
fun ArrivalWatch(model: TripViewModel) {
    val activity = LocalActivity.current ?: return
    var access by remember { mutableStateOf(activity.locationAccess) }
    LifecycleResumeEffect(Unit) {
        access = activity.locationAccess
        onPauseOrDispose {}
    }

    var askedAt by remember { mutableLongStateOf(0) }
    val ask = rememberLauncherForActivityResult(RequestMultiplePermissions()) {
        access = activity.locationAccess
        // Android does not say when it has stopped showing the question. It then answers faster than anyone could.
        val unseen = SystemClock.elapsedRealtime() - askedAt < 500
        if (access == LocationAccess.NOT_ALLOWED && unseen) {
            activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", activity.packageName, null)))
        }
    }

    when (access) {
        LocationAccess.NOT_ALLOWED -> TurnOnCard(stringResource(R.string.arrival_not_allowed)) {
            askedAt = SystemClock.elapsedRealtime()
            ask.launch(arrayOf(ACCESS_FINE_LOCATION, ACCESS_COARSE_LOCATION))
        }
        LocationAccess.SWITCHED_OFF -> TurnOnCard(stringResource(R.string.arrival_switched_off)) {
            activity.startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
        }
        LocationAccess.ALLOWED -> {
            val lifecycle = LocalLifecycleOwner.current.lifecycle
            LaunchedEffect(lifecycle, model) {
                lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { activity.positions().collect(model::moved) }
            }
            Text(
                stringResource(if (model.nearby) R.string.arrival_nearby else R.string.arrival_watching),
                style = Lettering.note,
                color = if (model.nearby) SecretTheme.colors.accent else SecretTheme.colors.textSoft,
            )
        }
    }
}

/**
 * What the button for having arrived does. A place cannot be hidden again once it is open, so unless the traveller
 * is known to be close by it asks first.
 */
@Composable
fun rememberArrive(model: TripViewModel): () -> Unit {
    var asking by rememberSaveable { mutableStateOf(false) }
    if (asking) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.arrive_ask_title), style = Lettering.button) },
            text = { Text(stringResource(if (model.farAway) R.string.arrive_ask_far else R.string.arrive_ask_text), style = Lettering.body) },
            confirmButton = {
                TextButton({
                    asking = false
                    model.arrive()
                }) { Text(stringResource(R.string.arrive_ask_yes), style = Lettering.cardTitle) }
            },
            dismissButton = {
                TextButton({ asking = false }) { Text(stringResource(R.string.arrive_ask_no), style = Lettering.cardTitle) }
            },
        )
    }
    return { if (model.nearby) model.arrive() else asking = true }
}
