package com.taetaeso.mysterytrip.alert

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.AlarmManagerCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.edit
import androidx.core.content.getSystemService
import com.taetaeso.mysterytrip.data.model.TripPublic
import java.time.Instant

/** Has the phone wake [ReturnAlarmReceiver] at return_alert_at. */
class ReturnAlarm(private val context: Context) : OneAlarm.Phone {

    private val alarms = checkNotNull(context.getSystemService<AlarmManager>())

    /** Only the code of a trip and a time. */
    private val kept = context.getSharedPreferences("return_alarm", Context.MODE_PRIVATE)

    override var waking: OneAlarm.Waking?
        get() {
            val code = kept.getString(CODE, null) ?: return null
            return OneAlarm.Waking(code, Instant.ofEpochMilli(kept.getLong(AT, 0)))
        }
        set(value) = kept.edit {
            if (value == null) clear() else putString(CODE, value.code).putLong(AT, value.at.toEpochMilli())
        }

    override fun wake(trip: TripPublic) {
        val at = trip.returnAlertAt.toInstant()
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

    override fun cancel() {
        val intent = Intent(context, ReturnAlarmReceiver::class.java)
        PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE)?.let {
            alarms.cancel(it)
            it.cancel()
        }
    }

    override fun dismiss(code: String) {
        NotificationManagerCompat.from(context).cancel(code, ReturnAlarmReceiver.NOTIFICATION)
    }

    private companion object {
        const val CODE = "code"
        const val AT = "at"
    }
}
