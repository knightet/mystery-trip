package com.taetaeso.mysterytrip.location

import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.content.Context
import android.content.pm.PackageManager
import android.location.LocationManager
import android.os.Build
import android.os.Looper
import androidx.annotation.RequiresPermission
import androidx.core.content.ContextCompat
import androidx.core.content.getSystemService
import androidx.core.location.LocationListenerCompat
import androidx.core.location.LocationManagerCompat
import androidx.core.location.LocationRequestCompat
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

/** What keeps the app from knowing where it is. An approximate location is of no use: it may be kilometres off. */
enum class LocationAccess { ALLOWED, NOT_ALLOWED, SWITCHED_OFF }

val Context.locationAccess: LocationAccess
    get() = when {
        ContextCompat.checkSelfPermission(this, ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED -> LocationAccess.NOT_ALLOWED
        !LocationManagerCompat.isLocationEnabled(locationManager) -> LocationAccess.SWITCHED_OFF
        else -> LocationAccess.ALLOWED
    }

/** Positions for as long as somebody collects them. */
@RequiresPermission(ACCESS_FINE_LOCATION)
fun Context.positions(every: Duration = 5.seconds): Flow<Position> = callbackFlow {
    val manager = locationManager
    val listener = LocationListenerCompat {
        if (it.hasAccuracy()) trySend(Position(it.latitude, it.longitude, it.accuracy))
    }
    val request = LocationRequestCompat.Builder(every.inWholeMilliseconds)
        .setQuality(LocationRequestCompat.QUALITY_HIGH_ACCURACY)
        .build()
    val all = manager.allProviders
    val providers =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && LocationManager.FUSED_PROVIDER in all) listOf(LocationManager.FUSED_PROVIDER)
        else listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER).filter { it in all }
    providers.forEach { LocationManagerCompat.requestLocationUpdates(manager, it, request, listener, Looper.getMainLooper()) }
    awaitClose { manager.removeUpdates(listener) }
}

private val Context.locationManager get() = checkNotNull(getSystemService<LocationManager>())
