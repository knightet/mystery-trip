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
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import com.taetaeso.mysterytrip.location.LocationAccess
import com.taetaeso.mysterytrip.location.Position
import com.taetaeso.mysterytrip.location.locationAccess
import com.taetaeso.mysterytrip.location.positions
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.time.Duration.Companion.seconds

/**
 * @param locating the phone is finding itself
 * @param lost it could not, the last time
 * @param ask looks once, after asking for the permission if need be
 */
class Locate(val locating: Boolean, val lost: Boolean, val ask: () -> Unit)

/** Where the phone is, only when the traveller presses a button for it. */
@Composable
fun rememberLocate(onFound: (Position) -> Unit): Locate {
    val activity = LocalActivity.current
    val scope = rememberCoroutineScope()
    var locating by remember { mutableStateOf(false) }
    var lost by remember { mutableStateOf(false) }

    @SuppressLint("MissingPermission") // only called when ALLOWED
    fun look(where: Activity) {
        locating = true
        lost = false
        scope.launch {
            val position = withTimeoutOrNull(LOOK_FOR.seconds) { where.positions().first() }
            locating = false
            if (position == null) lost = true else onFound(position)
        }
    }

    val permit = rememberLauncherForActivityResult(RequestMultiplePermissions()) {
        activity?.takeIf { it.locationAccess == LocationAccess.ALLOWED }?.let(::look)
    }
    return Locate(locating, lost) {
        when (activity?.locationAccess) {
            LocationAccess.ALLOWED -> look(activity)
            LocationAccess.NOT_ALLOWED -> permit.launch(arrayOf(ACCESS_FINE_LOCATION, ACCESS_COARSE_LOCATION))
            LocationAccess.SWITCHED_OFF -> activity.startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
            null -> Unit
        }
    }
}

/** How long to wait for the phone to find itself. */
private const val LOOK_FOR = 20
