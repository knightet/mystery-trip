package com.taetaeso.mysterytrip.alert

import android.Manifest
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationChannelCompat
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.taetaeso.mysterytrip.MainActivity
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.ServerTime
import com.taetaeso.mysterytrip.data.model.inSeoul
import com.taetaeso.mysterytrip.inChosenLanguage
import com.taetaeso.mysterytrip.ui.parts.withoutMarks

/** Shows the notification. It never names a place: anyone may see it on the lock screen. */
class ReturnAlarmReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        val code = intent.getStringExtra(CODE) ?: return
        val leaveBy = ServerTime.parse(intent.getStringExtra(LEAVE_BY) ?: return)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return

        val words = context.inChosenLanguage()
        val manager = NotificationManagerCompat.from(context)
        manager.createNotificationChannel(
            NotificationChannelCompat.Builder(CHANNEL, NotificationManagerCompat.IMPORTANCE_HIGH)
                .setName(words.getString(R.string.alert_channel))
                .build(),
        )
        val open = PendingIntent.getActivity(
            context,
            code.hashCode(), // another trip must not change where this one leads
            MainActivity.wayHome(context, code),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        manager.notify(
            code,
            NOTIFICATION,
            NotificationCompat.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_clock)
                .setContentTitle(words.getString(R.string.last_ride_now))
                .setContentText(words.getString(R.string.last_ride_leave_by, leaveBy.inSeoul()).withoutMarks())
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setContentIntent(open)
                .setAutoCancel(true)
                .build(),
        )
    }

    companion object {
        const val CODE = "code"
        const val LEAVE_BY = "leave_by"
        const val NOTIFICATION = 1
        private const val CHANNEL = "last_ride"
    }
}
