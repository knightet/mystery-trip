package com.taetaeso.mysterytrip.ui.trip

import android.Manifest
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationManagerCompat
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.ui.parts.IconTile
import com.taetaeso.mysterytrip.ui.parts.PlainCard
import com.taetaeso.mysterytrip.ui.parts.emphasized
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** Asks once, when the trip begins. The trip goes on whatever the answer is. */
@Composable
fun AskForNotifications() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
    val context = LocalContext.current
    var asked by rememberSaveable { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(RequestPermission()) {}
    LaunchedEffect(Unit) {
        if (!asked && !NotificationManagerCompat.from(context).areNotificationsEnabled()) {
            asked = true
            ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}

/** Only there while notifications are switched off. */
@Composable
fun NotificationsOffCard() {
    val context = LocalContext.current
    fun allowed() = NotificationManagerCompat.from(context).areNotificationsEnabled()
    var on by remember { mutableStateOf(allowed()) }
    LifecycleResumeEffect(Unit) {
        on = allowed()
        onPauseOrDispose {}
    }
    if (on) return
    TurnOnCard(stringResource(R.string.alert_off), R.drawable.ic_bell) {
        context.startActivity(
            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName),
        )
    }
}

/** Says what the traveller misses while something is switched off. */
@Composable
fun TurnOnCard(text: String, @DrawableRes icon: Int, onTurnOn: () -> Unit) {
    PlainCard {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(icon)
            Text(text.emphasized(), Modifier.weight(1f), style = Lettering.note, color = SecretTheme.colors.textSoft)
            TextButton(onTurnOn) { Text(stringResource(R.string.turn_on), style = Lettering.cardTitle) }
        }
    }
}

/** For a traveller who has the app open when it is time, or has notifications switched off. */
@Composable
fun TimeToGoDialog(leaveBy: ServerTime, onLater: () -> Unit, onWayHome: () -> Unit) {
    AlertDialog(
        onDismissRequest = onLater,
        icon = { Icon(painterResource(R.drawable.ic_clock), null, tint = SecretTheme.colors.accent) },
        title = { Text(stringResource(R.string.last_ride_now), style = Lettering.button) },
        text = { Text(stringResource(R.string.last_ride_leave_by, leaveBy.inSeoul()).emphasized(), style = Lettering.body) },
        confirmButton = { TextButton(onWayHome) { Text(stringResource(R.string.alert_way_home), style = Lettering.cardTitle) } },
        dismissButton = { TextButton(onLater) { Text(stringResource(R.string.alert_later), style = Lettering.cardTitle) } },
    )
}
