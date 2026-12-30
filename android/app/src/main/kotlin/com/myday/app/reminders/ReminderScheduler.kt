package com.myday.app.reminders

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import com.myday.app.data.MyDayDatabase
import com.myday.app.data.SettingsStore
import com.myday.app.domain.AppConstants
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TimeUtil
import java.time.LocalTime

class ReminderScheduler(
    private val context: Context,
    private val database: MyDayDatabase,
    private val settingsStore: SettingsStore,
) {
    private val alarmManager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    fun rescheduleAll() {
        val now = TimeUtil.nowLocal()
        val settings = settingsStore.load()
        database.ensureUpcomingTaskReminders(now)

        // Schedule waiting reminders & task notifications
        val waiting = database.listActiveReminders(standaloneOnly = false)
            .filter { it.status == AppConstants.REMINDER_STATUS_WAITING }

        if (settings.notificationsOn) {
            waiting.forEach { scheduleReminder(it) }
            scheduleBrief("morning", settings.morningBriefOn, settings.morningBriefTime)
            scheduleBrief("evening", settings.eveningBriefOn, settings.eveningBriefTime)
        } else {
            waiting.forEach { cancelReminder(it.id) }
            cancelBrief("morning")
            cancelBrief("evening")
        }
    }

    fun scheduleReminder(rem: ReminderRecord) {
        val settings = settingsStore.load()
        if (!settings.notificationsOn || rem.status != AppConstants.REMINDER_STATUS_WAITING) {
            cancelReminder(rem.id)
            return
        }
        val fireDt = TimeUtil.parseIsoLocal(rem.fireAt) ?: return
        val now = TimeUtil.nowLocal()
        // If overdue by more than 24h, leave it in "Pending from before" without spamming old alarms
        if (fireDt.isBefore(now.minusHours(24))) return
        val triggerMs = if (fireDt.isBefore(now)) {
            System.currentTimeMillis() + 5_000L
        } else {
            fireDt.toInstant().toEpochMilli()
        }

        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE_REMINDER
            putExtra(ReminderReceiver.EXTRA_REMINDER_ID, rem.id)
            putExtra(ReminderReceiver.EXTRA_STEP_SEQ, rem.stepSeq)
        }
        val pi = PendingIntent.getBroadcast(
            context,
            requestCodeForReminder(rem.id),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        scheduleAlarm(triggerMs, pi)
    }

    fun cancelReminder(reminderId: Long) {
        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE_REMINDER
        }
        val pi = PendingIntent.getBroadcast(
            context,
            requestCodeForReminder(reminderId),
            intent,
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        )
        if (pi != null) {
            alarmManager.cancel(pi)
            pi.cancel()
        }
    }

    fun scheduleBrief(kind: String, enabled: Boolean, hhmm: String) {
        if (!enabled) {
            cancelBrief(kind)
            return
        }
        val now = TimeUtil.nowLocal()
        val time = TimeUtil.parseTime(hhmm) ?: if (kind == "morning") LocalTime.of(8, 0) else LocalTime.of(20, 30)
        var target = TimeUtil.combineLocal(now.toLocalDate(), time)
        if (!target.isAfter(now)) {
            target = target.plusDays(1)
        }
        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE_BRIEF
            putExtra(ReminderReceiver.EXTRA_BRIEF_KIND, kind)
        }
        val pi = PendingIntent.getBroadcast(
            context,
            requestCodeForBrief(kind),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        scheduleAlarm(target.toInstant().toEpochMilli(), pi)
    }

    fun cancelBrief(kind: String) {
        val intent = Intent(context, ReminderReceiver::class.java).apply {
            action = ReminderReceiver.ACTION_FIRE_BRIEF
        }
        val pi = PendingIntent.getBroadcast(
            context,
            requestCodeForBrief(kind),
            intent,
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        )
        if (pi != null) {
            alarmManager.cancel(pi)
            pi.cancel()
        }
    }

    private fun scheduleAlarm(triggerAtMillis: Long, pendingIntent: PendingIntent) {
        val canExact = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            alarmManager.canScheduleExactAlarms()
        } else {
            true
        }
        try {
            if (canExact) {
                alarmManager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMillis, pendingIntent)
            } else {
                alarmManager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMillis, pendingIntent)
            }
        } catch (_: SecurityException) {
            alarmManager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMillis, pendingIntent)
        }
    }

    private fun requestCodeForReminder(id: Long): Int = (50000L + (id % 200000L)).toInt()

    private fun requestCodeForBrief(kind: String): Int = if (kind == "morning") 40001 else 40002
}
