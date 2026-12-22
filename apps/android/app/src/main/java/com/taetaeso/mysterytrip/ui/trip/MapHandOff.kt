package com.taetaeso.mysterytrip.ui.trip

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import com.taetaeso.mysterytrip.BuildConfig
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.net.URLEncoder

/**
 * TRIAL, to be compared with the map and the [RouteCard] inside the app: the way to the next place in the map app the
 * traveller already has. docs/decisions.md (12/18) says not to hand over to map apps, so this is not to be merged
 * before the team changes that.
 *
 * Neither link says where the way starts. Both map apps then take the phone's own location, so it never passes
 * through here.
 */
enum class MapApp(@param:StringRes val label: Int, val packageName: String) {
    /** guide.ncloud-docs.com/docs/application-maps-url-scheme-vpc */
    NAVER(R.string.handoff_naver, "com.nhn.android.nmap") {
        override fun link(to: Destination): String {
            val way = if (to.onFoot) "walk" else "public"
            return "nmap://route/$way?dlat=${to.lat}&dlng=${to.lng}&dname=${to.label.encoded()}&appname=${BuildConfig.APPLICATION_ID}"
        }

        override fun withoutApp(to: Destination) = "market://details?id=$packageName"
    },

    /**
     * developers.google.com/maps/documentation/urls/get-started. Always by public transport: in Korea Google had no
     * directions on foot or by car yet in November 2026. The link cannot carry a name, only the position.
     */
    GOOGLE(R.string.handoff_google, "com.google.android.apps.maps") {
        override fun link(to: Destination) =
            "https://www.google.com/maps/dir/?api=1&destination=${"${to.lat},${to.lng}".encoded()}&travelmode=transit"

        override fun withoutApp(to: Destination) = link(to) // the same page in the browser
    };

    /** What opens the way in the app. */
    abstract fun link(to: Destination): String

    /** What to open on a phone that does not have the app. */
    abstract fun withoutApp(to: Destination): String
}

/** @param label what the map app may call the place. Not its name while that is a secret */
data class Destination(val lat: Double, val lng: Double, val label: String, val onFoot: Boolean)

/** Null while the server gives no position. [secretLabel] stands in for a name that is not out yet. */
fun TripStep.Open.destination(route: StepRoute?, secretLabel: String): Destination? {
    val legs = route?.legs.orEmpty()
    return Destination(
        lat ?: return null,
        lng ?: return null,
        label = name ?: secretLabel,
        onFoot = legs.isNotEmpty() && legs.all { it.mode == RouteMode.WALK },
    )
}

/**
 * The ones on the phone first. Google has no way on foot in Korea, so for a walk NAVER leads even where it is still to
 * be installed.
 */
fun mapAppsFor(to: Destination, installed: (MapApp) -> Boolean): List<MapApp> =
    if (to.onFoot) listOf(MapApp.NAVER, MapApp.GOOGLE) else MapApp.entries.sortedByDescending(installed)

/** A space as %20: in these links a plus would be shown as a plus. */
private fun String.encoded() = URLEncoder.encode(this, "UTF-8").replace("+", "%20")

private fun Context.has(app: MapApp) = try {
    packageManager.getApplicationInfo(app.packageName, 0).enabled
} catch (_: PackageManager.NameNotFoundException) {
    false
}

/** @return false when nothing on this phone can open it */
private fun Context.open(app: MapApp, to: Destination, installed: Boolean): Boolean {
    val intent = Intent(Intent.ACTION_VIEW, (if (installed) app.link(to) else app.withoutApp(to)).toUri())
        .addCategory(Intent.CATEGORY_BROWSABLE)
    if (installed) intent.setPackage(app.packageName)
    return try {
        startActivity(intent)
        true
    } catch (_: ActivityNotFoundException) {
        false
    }
}

/** The button, and the choice between the map apps behind it. */
@Composable
fun MapHandOffCard(heading: TripStep.Open, route: StepRoute?) {
    val to = heading.destination(route, stringResource(R.string.handoff_secret_label)) ?: return
    var choosing by rememberSaveable { mutableStateOf(false) }

    PlainCard {
        Text(stringResource(R.string.handoff_title), style = Lettering.cardTitle)
        Text(stringResource(R.string.handoff_note), style = Lettering.note, color = SecretTheme.colors.textSoft)
        SideButton(stringResource(R.string.handoff_open), { choosing = true }, Modifier.fillMaxWidth())
    }
    if (choosing) ChooseMapApp(to, secret = heading.name == null, onClose = { choosing = false })
}

@Composable
private fun ChooseMapApp(to: Destination, secret: Boolean, onClose: () -> Unit) {
    val context = LocalContext.current
    val apps = remember(to) { mapAppsFor(to, context::has).map { it to context.has(it) } }
    var failed by remember { mutableStateOf(false) }

    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(stringResource(R.string.handoff_choose), style = Lettering.button) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (secret) Text(stringResource(R.string.handoff_spoiler), style = Lettering.body, color = SecretTheme.colors.warning)
                if (to.onFoot) Text(stringResource(R.string.handoff_on_foot), style = Lettering.body, color = SecretTheme.colors.textSoft)
                apps.forEach { (app, installed) ->
                    val name = stringResource(app.label)
                    SideButton(
                        when {
                            installed -> name
                            app == MapApp.NAVER -> stringResource(R.string.handoff_install, name)
                            else -> stringResource(R.string.handoff_browser, name)
                        },
                        { if (context.open(app, to, installed)) onClose() else failed = true },
                        Modifier.fillMaxWidth(),
                    )
                }
                if (failed) Text(stringResource(R.string.handoff_failed), style = Lettering.note, color = SecretTheme.colors.warning)
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClose) { Text(stringResource(R.string.cancel), style = Lettering.cardTitle) } },
    )
}
