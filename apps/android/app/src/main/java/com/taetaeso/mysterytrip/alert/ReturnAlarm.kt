package com.taetaeso.mysterytrip.alert

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.AlarmManagerCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.getSystemService
import com.taetaeso.mysterytrip.data.model.TripPublic
import java.time.Clock

/** Has the phone wake [ReturnAlarmReceiver] at return_alert_at. There is one trip at a time, so one alarm. */
class ReturnAlarm(private val context: Context, private val clock: Clock) : ReturnAlert {

    private val alarms = checkNotNull(context.getSystemService<AlarmManager>())

    override fun watch(trip: TripPublic) {
        val at = trip.returnAlertAt.toInstant()
        // Too late for an alarm. The trip screen says so by itself.
        if (at <= clock.instant()) return
        val intent = Intent(context, ReturnAlarmReceiver::class.java)
            .putExtra(ReturnAlarmReceiver.CODE, trip.shareCode)
            .putExtra(ReturnAlarmReceiver.LEAVE_BY, trip.leaveLastPlaceBy.toString())
        val wake = PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        // An inexact alarm may come an hour late, which is after the last ride has left.
        if (AlarmManagerCompat.canScheduleExactAlarms(alarms)) {
            AlarmManagerCompat.setExactAndAllowWhileIdle(alarms, AlarmManager.RTC_WAKEUP, at.toEpochMilli(), wake)
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at.toEpochMilli(), wake)
        }
    }

    override fun forget() {
        val intent = Intent(context, ReturnAlarmReceiver::class.java)
        PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE)?.let {
            alarms.cancel(it)
            it.cancel()
        }
        NotificationManagerCompat.from(context).cancel(ReturnAlarmReceiver.NOTIFICATION)
    }
}
