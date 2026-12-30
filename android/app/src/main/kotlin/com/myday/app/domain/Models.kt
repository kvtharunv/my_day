package com.myday.app.domain

object AppConstants {
    const val APP_NAME = "My Day"

    const val PRIORITY_LOW = "low"
    const val PRIORITY_NORMAL = "normal"
    const val PRIORITY_HIGH = "high"
    val PRIORITIES = listOf(PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_HIGH)

    fun priorityLabel(priority: String): String = when (priority) {
        PRIORITY_HIGH -> "High"
        PRIORITY_LOW -> "Low"
        else -> "Normal"
    }

    fun priorityRank(priority: String): Int = when (priority) {
        PRIORITY_HIGH -> 3
        PRIORITY_NORMAL -> 2
        else -> 1
    }

    const val TYPE_TASK = "Task"
    const val TYPE_CALL = "Call"
    const val TYPE_MEETING = "Meeting"
    const val TYPE_ROUTINE = "Daily routine"
    val TASK_TYPES = listOf(TYPE_TASK, TYPE_CALL, TYPE_MEETING, TYPE_ROUTINE)

    const val REPEAT_ONCE = "once"
    const val REPEAT_DAILY = "daily"
    const val REPEAT_WEEKDAYS = "weekdays"
    const val REPEAT_WEEKLY = "weekly"
    val REPEAT_MODES = listOf(REPEAT_ONCE, REPEAT_DAILY, REPEAT_WEEKDAYS, REPEAT_WEEKLY)
    val REPEATING_MODES = listOf(REPEAT_DAILY, REPEAT_WEEKDAYS, REPEAT_WEEKLY)

    fun repeatLabel(mode: String): String = when (mode) {
        REPEAT_DAILY -> "Daily"
        REPEAT_WEEKDAYS -> "Weekdays (Mon–Fri)"
        REPEAT_WEEKLY -> "Weekly"
        else -> "Once"
    }

    const val REMINDER_BEHAVIOR_ONE_TIME = "one_time"
    const val REMINDER_BEHAVIOR_ASK_NEXT = "ask_next"
    val REMINDER_BEHAVIORS = listOf(REMINDER_BEHAVIOR_ONE_TIME, REMINDER_BEHAVIOR_ASK_NEXT)

    fun reminderBehaviorLabel(behavior: String): String = when (behavior) {
        REMINDER_BEHAVIOR_ASK_NEXT -> "Ask next reminder"
        else -> "One time"
    }

    const val REMINDER_CATEGORY_WORK = "Work"
    const val REMINDER_CATEGORY_CALL = "Call"
    const val REMINDER_CATEGORY_MEETING = "Meeting"
    const val REMINDER_CATEGORY_PAYMENT = "Payment"
    const val REMINDER_CATEGORY_PERSONAL = "Personal"
    const val REMINDER_CATEGORY_OTHER = "Other"
    val REMINDER_CATEGORIES = listOf(
        REMINDER_CATEGORY_WORK,
        REMINDER_CATEGORY_CALL,
        REMINDER_CATEGORY_MEETING,
        REMINDER_CATEGORY_PAYMENT,
        REMINDER_CATEGORY_PERSONAL,
        REMINDER_CATEGORY_OTHER,
    )

    const val REMINDER_ITEM_KIND_REMINDER = "reminder"
    const val REMINDER_ITEM_KIND_TASK_NOTIFY = "task_notify"

    const val REMINDER_STAGE_MAIN = "main"
    const val REMINDER_STAGE_WARN_10M = "warn_10m"

    const val REMINDER_STATUS_WAITING = "waiting"
    const val REMINDER_STATUS_WAITING_CHOICE = "waiting_choice"
    const val REMINDER_STATUS_DONE = "done"
    const val REMINDER_STATUS_REMOVED = "removed"
    const val REMINDER_STATUS_CANCELLED = "cancelled"

    const val REMINDER_NONE = "none"
    const val REMINDER_AT_START = "at_start"
    const val REMINDER_10M = "10m_before"
    const val REMINDER_1H = "1h_before"
    const val REMINDER_1D = "1d_before"
    const val REMINDER_CUSTOM = "custom"
    val REMINDER_MODES = listOf(
        REMINDER_NONE,
        REMINDER_AT_START,
        REMINDER_10M,
        REMINDER_1H,
        REMINDER_1D,
        REMINDER_CUSTOM,
    )

    fun reminderModeLabel(mode: String, customMinutes: Int = 0): String = when (mode) {
        REMINDER_AT_START -> "At start time"
        REMINDER_10M -> "10 min before"
        REMINDER_1H -> "1 hour before"
        REMINDER_1D -> "1 day before"
        REMINDER_CUSTOM -> if (customMinutes > 0) "$customMinutes min before" else "Custom"
        else -> "None"
    }

    val TEMPLATE_CATEGORIES = listOf("Workday", "Holiday", "Custom")
}

data class TaskRecord(
    val id: Long,
    val title: String,
    val notes: String,
    val dueDate: String, // YYYY-MM-DD
    val startTime: String?, // HH:MM 24h
    val priority: String,
    val important: Boolean,
    val taskType: String,
    val callPerson: String,
    val callPhone: String,
    val repeatMode: String,
    val reminderMode: String,
    val customMinutes: Int,
    val reminderCustomAt: String?,
    val createdAt: String,
    val updatedAt: String,
    val seriesId: String? = null,
    val isPaused: Boolean = false,
    val reminderBehavior: String = AppConstants.REMINDER_BEHAVIOR_ONE_TIME,
    val isCompulsory: Boolean = true,
    val warn10mBefore: Boolean = false,
    val notifyAtTime: Boolean = false,
)

data class TaskOccurrence(
    val task: TaskRecord,
    val occurrenceDate: String, // YYYY-MM-DD
    val status: String, // "open" | "done" | "skipped"
    val completedAt: String? = null,
) {
    val isDone: Boolean get() = status == "done"
    val isSkipped: Boolean get() = status == "skipped"
    val isOpen: Boolean get() = status == "open"
}

data class ReminderRecord(
    val id: Long,
    val taskId: Long?,
    val occurrenceDate: String?,
    val title: String,
    val callPerson: String,
    val callPhone: String,
    val important: Boolean,
    val behavior: String, // "one_time" | "ask_next"
    val status: String, // "waiting" | "waiting_choice" | "done" | "removed" | "cancelled"
    val fireAt: String, // ISO local datetime
    val baseFireAt: String,
    val lastFiredAt: String?,
    val firedCount: Int,
    val stepSeq: Int,
    val completedAt: String?,
    val createdAt: String,
    val updatedAt: String,
    val category: String = AppConstants.REMINDER_CATEGORY_WORK,
    val notes: String = "",
    val itemKind: String = AppConstants.REMINDER_ITEM_KIND_REMINDER,
    val notifyStage: String = AppConstants.REMINDER_STAGE_MAIN,
)

data class TemplateTaskSpec(
    val title: String,
    val notes: String = "",
    val startTime: String? = null,
    val priority: String = AppConstants.PRIORITY_NORMAL,
    val important: Boolean = false,
    val taskType: String = AppConstants.TYPE_TASK,
    val callPerson: String = "",
    val callPhone: String = "",
    val reminderMode: String = AppConstants.REMINDER_NONE,
    val customMinutes: Int = 0,
    val warn10mBefore: Boolean = false,
    val notifyAtTime: Boolean = false,
)

data class TemplateRecord(
    val id: Long,
    val name: String,
    val category: String,
    val createdAt: String,
    val updatedAt: String,
    val tasks: List<TemplateTaskSpec>,
)

data class BriefRecord(
    val id: Long,
    val kind: String, // "morning" | "evening"
    val briefDate: String,
    val shownAt: String,
    val title: String,
    val body: String,
)

data class AppSettings(
    val notificationsOn: Boolean = true,
    val themeMode: String = "system", // "system" | "light" | "dark"
    val morningBriefOn: Boolean = true,
    val morningBriefTime: String = "08:00",
    val eveningBriefOn: Boolean = true,
    val eveningBriefTime: String = "20:30",
)

data class QuickAddParseResult(
    val rawText: String,
    val ok: Boolean,
    val needsClarification: Boolean,
    val title: String,
    val dueDate: String,
    val startTime: String?,
    val priority: String,
    val important: Boolean,
    val taskType: String,
    val callPerson: String,
    val repeatMode: String,
    val reminderMode: String,
    val customMinutes: Int,
    val explicitDate: Boolean,
    val itemKind: String = "task", // "task" | "reminder"
    val kindUncertain: Boolean = false,
    val reminderCategory: String = AppConstants.REMINDER_CATEGORY_WORK,
    val warn10mBefore: Boolean = false,
    val previewReminderTime: String? = null,
    val questions: List<String> = emptyList(),
    val warnings: List<String> = emptyList(),
)

data class TaskDraft(
    val id: Long? = null,
    val title: String = "",
    val notes: String = "",
    val dueDate: String = TimeUtil.todayIso(),
    val startTime: String? = null,
    val priority: String = AppConstants.PRIORITY_NORMAL,
    val important: Boolean = false,
    val taskType: String = AppConstants.TYPE_TASK,
    val callPerson: String = "",
    val callPhone: String = "",
    val repeatMode: String = AppConstants.REPEAT_ONCE,
    val reminderMode: String = AppConstants.REMINDER_NONE,
    val customMinutes: Int = 0,
    val reminderBehavior: String = AppConstants.REMINDER_BEHAVIOR_ONE_TIME,
    val warn10mBefore: Boolean = false,
    val notifyAtTime: Boolean = false,
)

data class ReminderDraft(
    val id: Long? = null,
    val title: String = "",
    val category: String = AppConstants.REMINDER_CATEGORY_WORK,
    val notes: String = "",
    val callPerson: String = "",
    val callPhone: String = "",
    val important: Boolean = false,
    val behavior: String = AppConstants.REMINDER_BEHAVIOR_ONE_TIME,
    val date: String = TimeUtil.todayIso(),
    val time: String = "09:00",
)

enum class AppTab(val label: String) {
    TODAY("Today"),
    CALENDAR("Calendar"),
    DAILY("Daily"),
    REMINDERS("Reminders"),
    COMPLETED("Done"),
}
