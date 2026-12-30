package com.myday.app.reminders

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.myday.app.MainActivity
import com.myday.app.R
import com.myday.app.domain.AppConstants
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TimeUtil

object ReminderNotifications {
    const val CHANNEL_REMINDERS = "my_day_reminders"
    const val CHANNEL_TASKS = "my_day_tasks"
    const val CHANNEL_BRIEFS = "my_day_briefs"

    const val EXTRA_OPEN_TAB = "open_tab"
    const val EXTRA_REMINDER_ID = "reminder_id"

    fun ensureChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannels(
            listOf(
                NotificationChannel(
                    CHANNEL_REMINDERS,
                    "Flexible Reminders",
                    NotificationManager.IMPORTANCE_HIGH,
                ).apply {
                    description = "Alerts for flexible one-time and ask-next reminders"
                    enableVibration(true)
                },
                NotificationChannel(
                    CHANNEL_TASKS,
                    "Compulsory Tasks",
                    NotificationManager.IMPORTANCE_HIGH,
                ).apply {
                    description = "Start-time alerts and 10-minute warnings for tasks"
                    enableVibration(true)
                },
                NotificationChannel(
                    CHANNEL_BRIEFS,
                    "Morning & Evening Briefs",
                    NotificationManager.IMPORTANCE_DEFAULT,
                ).apply {
                    description = "Daily Morning Brief and Evening Review summaries"
                },
            )
        )
    }

    fun canPostNotifications(context: Context): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            NotificationManagerCompat.from(context).areNotificationsEnabled()
        }
    }

    fun notificationIdForReminder(reminderId: Long): Int = (10000L + (reminderId % 100000L)).toInt()

    fun notificationIdForBrief(kind: String): Int = if (kind == "morning") 9001 else 9002

    fun cancelReminderNotification(context: Context, reminderId: Long) {
        NotificationManagerCompat.from(context).cancel(notificationIdForReminder(reminderId))
    }

    fun showReminderNotification(context: Context, rem: ReminderRecord) {
        ensureChannels(context)
        if (!canPostNotifications(context)) return

        val isTaskNotify = rem.itemKind == AppConstants.REMINDER_ITEM_KIND_TASK_NOTIFY
        val isWarn10m = rem.notifyStage == AppConstants.REMINDER_STAGE_WARN_10M
        val channelId = if (isTaskNotify) CHANNEL_TASKS else CHANNEL_REMINDERS

        val title = when {
            isTaskNotify && isWarn10m -> "Task in 10 min: ${rem.title}"
            isTaskNotify -> "Compulsory task: ${rem.title}"
            else -> "Reminder (${rem.category}): ${rem.title}"
        }

        val parts = mutableListOf<String>()
        when {
            isTaskNotify && isWarn10m -> parts.add("Compulsory · 10-minute warning")
            isTaskNotify -> parts.add("Compulsory — must complete today")
            else -> parts.add("Flexible · ${rem.category}")
        }
        if (rem.callPerson.isNotBlank()) {
            val phonePart = if (rem.callPhone.isNotBlank()) " (${rem.callPhone})" else ""
            parts.add("Call ${rem.callPerson}$phonePart")
        }
        parts.add(TimeUtil.formatFireAtShort(rem.fireAt))
        if (rem.notes.isNotBlank()) parts.add(rem.notes.take(120))
        val body = parts.joinToString(" — ")

        val openTab = if (isTaskNotify) "TODAY" else "REMINDERS"
        val openIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_OPEN_TAB, openTab)
            putExtra(EXTRA_REMINDER_ID, rem.id)
        }
        val contentPending = PendingIntent.getActivity(
            context,
            notificationIdForReminder(rem.id),
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val builder = NotificationCompat.Builder(context, channelId)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setContentIntent(contentPending)

        val showActions = isTaskNotify || rem.behavior == AppConstants.REMINDER_BEHAVIOR_ASK_NEXT
        if (showActions) {
            val doneIntent = Intent(context, ReminderReceiver::class.java).apply {
                action = ReminderReceiver.ACTION_POPUP_DONE
                putExtra(ReminderReceiver.EXTRA_REMINDER_ID, rem.id)
            }
            val donePending = PendingIntent.getBroadcast(
                context,
                notificationIdForReminder(rem.id) + 200000,
                doneIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            builder.addAction(
                0,
                if (isTaskNotify) "Mark completed" else "Done",
                donePending,
            )

            if (!isWarn10m) {
                val snoozeIntent = Intent(context, ReminderReceiver::class.java).apply {
                    action = ReminderReceiver.ACTION_POPUP_SNOOZE_10M
                    putExtra(ReminderReceiver.EXTRA_REMINDER_ID, rem.id)
                }
                val snoozePending = PendingIntent.getBroadcast(
                    context,
                    notificationIdForReminder(rem.id) + 300000,
                    snoozeIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                builder.addAction(0, "Snooze 10m", snoozePending)
            }
        }

        try {
            NotificationManagerCompat.from(context).notify(notificationIdForReminder(rem.id), builder.build())
        } catch (_: SecurityException) {
            // Permission revoked concurrently
        }
    }

    fun showBriefNotification(context: Context, kind: String, title: String, body: String) {
        ensureChannels(context)
        if (!canPostNotifications(context)) return

        val openIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_OPEN_TAB, "TODAY")
        }
        val contentPending = PendingIntent.getActivity(
            context,
            notificationIdForBrief(kind),
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val notif = NotificationCompat.Builder(context, CHANNEL_BRIEFS)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(contentPending)
            .build()

        try {
            NotificationManagerCompat.from(context).notify(notificationIdForBrief(kind), notif)
        } catch (_: SecurityException) {
            // Ignore
        }
    }
}
