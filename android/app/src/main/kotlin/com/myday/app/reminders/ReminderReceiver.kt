package com.myday.app.reminders

import android.app.AlarmManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.myday.app.MyDayApp
import com.myday.app.domain.TimeUtil

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as MyDayApp
        val db = app.database
        val settingsStore = app.settingsStore
        val scheduler = app.scheduler
        val now = TimeUtil.nowLocal()

        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_TIME_CHANGED,
            Intent.ACTION_TIMEZONE_CHANGED,
            AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED,
            -> {
                scheduler.rescheduleAll()
            }

            ACTION_FIRE_REMINDER -> {
                val reminderId = intent.getLongExtra(EXTRA_REMINDER_ID, -1L)
                val stepSeq = intent.getIntExtra(EXTRA_STEP_SEQ, 0)
                if (reminderId <= 0L) return
                if (!settingsStore.load().notificationsOn) return

                val fired = db.markReminderFired(reminderId, stepSeq, now) ?: return
                ReminderNotifications.showReminderNotification(context, fired)
                scheduler.rescheduleAll()
            }

            ACTION_FIRE_BRIEF -> {
                val kind = intent.getStringExtra(EXTRA_BRIEF_KIND) ?: return
                val settings = settingsStore.load()
                val enabled = if (kind == "morning") settings.morningBriefOn else settings.eveningBriefOn
                val hhmm = if (kind == "morning") settings.morningBriefTime else settings.eveningBriefTime
                if (enabled) {
                    val brief = db.upsertBrief(kind, now)
                    if (settings.notificationsOn && db.shouldSendBriefPopupToday(kind, now.toLocalDate())) {
                        ReminderNotifications.showBriefNotification(context, kind, brief.title, brief.body)
                        db.markBriefPopupSentToday(kind, now.toLocalDate())
                    }
                }
                scheduler.scheduleBrief(kind, enabled, hhmm)
            }

            ACTION_POPUP_DONE -> {
                val reminderId = intent.getLongExtra(EXTRA_REMINDER_ID, -1L)
                if (reminderId <= 0L) return
                db.markReminderDone(reminderId, source = "notification", now = now)
                ReminderNotifications.cancelReminderNotification(context, reminderId)
                scheduler.rescheduleAll()
            }

            ACTION_POPUP_SNOOZE_10M -> {
                val reminderId = intent.getLongExtra(EXTRA_REMINDER_ID, -1L)
                if (reminderId <= 0L) return
                val updated = db.snoozeOrRescheduleReminder(
                    reminderId = reminderId,
                    targetDt = now.plusMinutes(10),
                    source = "notification",
                    now = now,
                )
                ReminderNotifications.cancelReminderNotification(context, reminderId)
                if (updated != null) {
                    scheduler.scheduleReminder(updated)
                }
            }
        }
    }

    companion object {
        const val ACTION_FIRE_REMINDER = "com.myday.app.ACTION_FIRE_REMINDER"
        const val ACTION_FIRE_BRIEF = "com.myday.app.ACTION_FIRE_BRIEF"
        const val ACTION_POPUP_DONE = "com.myday.app.ACTION_POPUP_DONE"
        const val ACTION_POPUP_SNOOZE_10M = "com.myday.app.ACTION_POPUP_SNOOZE_10M"

        const val EXTRA_REMINDER_ID = "reminder_id"
        const val EXTRA_STEP_SEQ = "step_seq"
        const val EXTRA_BRIEF_KIND = "brief_kind"
    }
}
