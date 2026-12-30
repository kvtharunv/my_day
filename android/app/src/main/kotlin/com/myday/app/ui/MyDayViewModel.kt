package com.myday.app.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.myday.app.MyDayApp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.AppSettings
import com.myday.app.domain.AppTab
import com.myday.app.domain.BriefRecord
import com.myday.app.domain.QuickAddParseResult
import com.myday.app.domain.QuickAddParser
import com.myday.app.domain.ReminderDraft
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskDraft
import com.myday.app.domain.TaskOccurrence
import com.myday.app.domain.TaskRecord
import com.myday.app.domain.TemplateRecord
import com.myday.app.domain.TemplateTaskSpec
import com.myday.app.domain.TimeUtil
import com.myday.app.reminders.ReminderNotifications
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.YearMonth
import java.time.ZonedDateTime

data class MyDayUiState(
    val selectedTab: AppTab = AppTab.TODAY,
    val settings: AppSettings = AppSettings(),
    val today: LocalDate = TimeUtil.todayLocal(),
    val selectedDate: LocalDate = TimeUtil.todayLocal(),
    val visibleMonth: YearMonth = YearMonth.now(),
    val todayOccurrences: List<TaskOccurrence> = emptyList(),
    val pendingPastTasks: List<TaskOccurrence> = emptyList(),
    val todayReminders: List<ReminderRecord> = emptyList(),
    val attentionReminders: List<ReminderRecord> = emptyList(),
    val morningBrief: BriefRecord? = null,
    val eveningBrief: BriefRecord? = null,
    val selectedDateOccurrences: List<TaskOccurrence> = emptyList(),
    val selectedDateReminders: List<ReminderRecord> = emptyList(),
    val monthTaskCounts: Map<String, Int> = emptyMap(),
    val monthReminderCounts: Map<String, Int> = emptyMap(),
    val dailyTasks: List<TaskRecord> = emptyList(),
    val templates: List<TemplateRecord> = emptyList(),
    val activeReminders: List<ReminderRecord> = emptyList(),
    val completedReminders: List<ReminderRecord> = emptyList(),
    val showFinishedReminders: Boolean = false,
    val completedSearch: String = "",
    val completedRange: String = "all", // all | today | 7d | 30d
    val completedTasks: List<TaskOccurrence> = emptyList(),
    val completedFilteredReminders: List<ReminderRecord> = emptyList(),
    val statusMessage: String? = null,
)

class MyDayViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as MyDayApp
    private val db = app.database
    private val settingsStore = app.settingsStore
    private val scheduler = app.scheduler

    private val _state = MutableStateFlow(MyDayUiState(settings = settingsStore.load()))
    val state: StateFlow<MyDayUiState> = _state.asStateFlow()

    init {
        refreshAll()
    }

    fun selectTab(tab: AppTab) {
        _state.update { it.copy(selectedTab = tab) }
        refreshAll()
    }

    fun selectTabByName(name: String?) {
        val tab = AppTab.entries.firstOrNull { it.name.equals(name, ignoreCase = true) } ?: return
        selectTab(tab)
    }

    fun selectCalendarDate(date: LocalDate) {
        _state.update { it.copy(selectedDate = date, visibleMonth = YearMonth.from(date)) }
        refreshAll()
    }

    fun changeMonth(delta: Long) {
        _state.update { it.copy(visibleMonth = it.visibleMonth.plusMonths(delta)) }
        refreshAll()
    }

    fun setShowFinishedReminders(show: Boolean) {
        _state.update { it.copy(showFinishedReminders = show) }
        refreshAll()
    }

    fun setCompletedFilter(search: String? = null, range: String? = null) {
        _state.update {
            it.copy(
                completedSearch = search ?: it.completedSearch,
                completedRange = range ?: it.completedRange,
            )
        }
        refreshAll()
    }

    fun consumeMessage() {
        _state.update { it.copy(statusMessage = null) }
    }

    fun parseQuickAdd(input: String): QuickAddParseResult = QuickAddParser.parse(input)

    fun refreshAll() {
        viewModelScope.launch {
            val snap = _state.value
            val loaded = withContext(Dispatchers.IO) {
                val now = TimeUtil.nowLocal()
                val today = now.toLocalDate()
                val settings = settingsStore.load()
                db.ensureUpcomingTaskReminders(now)

                // Keep today's in-app brief cards fresh when past their scheduled time
                val mTime = TimeUtil.parseTime(settings.morningBriefTime)
                val eTime = TimeUtil.parseTime(settings.eveningBriefTime)
                if (settings.morningBriefOn && (mTime == null || !now.toLocalTime().isBefore(mTime))) {
                    db.upsertBrief("morning", now)
                }
                if (settings.eveningBriefOn && (eTime == null || !now.toLocalTime().isBefore(eTime))) {
                    db.upsertBrief("evening", now)
                }

                val pendingPastTasks = db.getPendingPastTasks(today)
                val todayOccs = db.getTasksForDate(today)
                val activeRems = db.listActiveReminders(standaloneOnly = true)
                val todayRems = activeRems.filter { it.fireAt.startsWith(today.toString()) }
                val pendingPastRems = activeRems.filter { it.fireAt.take(10) < today.toString() }
                val waitingRems = activeRems.filter { it.status == AppConstants.REMINDER_STATUS_WAITING_CHOICE }
                val attentionRems = (waitingRems + pendingPastRems).distinctBy { it.id }

                val selDate = snap.selectedDate
                val visMonth = snap.visibleMonth

                val fromDate: LocalDate? = when (snap.completedRange) {
                    "today" -> today
                    "7d" -> today.minusDays(6)
                    "30d" -> today.minusDays(29)
                    else -> null
                }

                MyDayUiState(
                    selectedTab = snap.selectedTab,
                    settings = settings,
                    today = today,
                    selectedDate = selDate,
                    visibleMonth = visMonth,
                    todayOccurrences = todayOccs,
                    pendingPastTasks = pendingPastTasks,
                    todayReminders = todayRems,
                    attentionReminders = attentionRems,
                    morningBrief = db.getBriefForDate("morning", today),
                    eveningBrief = db.getBriefForDate("evening", today),
                    selectedDateOccurrences = db.getTasksForDate(selDate),
                    selectedDateReminders = activeRems.filter { it.fireAt.startsWith(selDate.toString()) },
                    monthTaskCounts = db.getTaskDatesInMonth(visMonth.year, visMonth.monthValue),
                    monthReminderCounts = db.getReminderDatesInMonth(visMonth.year, visMonth.monthValue),
                    dailyTasks = db.getAllRepeatingTasks(),
                    templates = db.listTemplates(),
                    activeReminders = activeRems,
                    completedReminders = db.listCompletedReminders(),
                    showFinishedReminders = snap.showFinishedReminders,
                    completedSearch = snap.completedSearch,
                    completedRange = snap.completedRange,
                    completedTasks = db.getCompletedHistory(snap.completedSearch, fromDate),
                    completedFilteredReminders = db.listCompletedReminders(snap.completedSearch, fromDate),
                    statusMessage = snap.statusMessage,
                )
            }
            _state.value = loaded
        }
    }

    // ------------------------------------------------------------ Tasks

    fun saveTask(draft: TaskDraft, message: String? = null) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                if (draft.id == null) db.createTask(draft) else db.updateTask(draft)
                scheduler.rescheduleAll()
            }
            postMessage(message ?: if (draft.id == null) "Task saved" else "Task updated")
            refreshAll()
        }
    }

    fun toggleTaskDone(taskId: Long, occurrenceDate: String, done: Boolean) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.setOccurrenceDone(taskId, occurrenceDate, done, source = "app")
                scheduler.rescheduleAll()
            }
            postMessage(if (done) "Task completed" else "Task reopened")
            refreshAll()
        }
    }

    fun skipTask(taskId: Long, occurrenceDate: String) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.skipOccurrence(taskId, occurrenceDate)
                scheduler.rescheduleAll()
            }
            postMessage("Occurrence skipped")
            refreshAll()
        }
    }

    fun moveTaskToDate(taskId: Long, targetDate: String) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.moveTaskToDate(taskId, targetDate)
                scheduler.rescheduleAll()
            }
            postMessage("Moved task to ${TimeUtil.formatDateShort(targetDate)}")
            refreshAll()
        }
    }

    fun setTaskPaused(taskId: Long, paused: Boolean) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.setTaskPaused(taskId, paused)
                scheduler.rescheduleAll()
            }
            postMessage(if (paused) "Daily task paused" else "Daily task resumed")
            refreshAll()
        }
    }

    fun deleteTask(taskId: Long) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.deleteTask(taskId)
                scheduler.rescheduleAll()
            }
            postMessage("Task deleted")
            refreshAll()
        }
    }

    // ------------------------------------------------------------ Reminders

    fun saveReminder(draft: ReminderDraft, message: String? = null) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                val saved = if (draft.id == null) db.createReminder(draft) else db.updateReminder(draft)
                scheduler.scheduleReminder(saved)
            }
            postMessage(message ?: if (draft.id == null) "Reminder scheduled" else "Reminder updated")
            refreshAll()
        }
    }

    fun deleteReminder(reminderId: Long) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                scheduler.cancelReminder(reminderId)
                ReminderNotifications.cancelReminderNotification(app, reminderId)
                db.deleteReminder(reminderId)
            }
            postMessage("Reminder deleted")
            refreshAll()
        }
    }

    fun markReminderDone(reminderId: Long) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.markReminderDone(reminderId, source = "app")
                scheduler.cancelReminder(reminderId)
                ReminderNotifications.cancelReminderNotification(app, reminderId)
            }
            postMessage("Reminder done")
            refreshAll()
        }
    }

    fun removeReminder(reminderId: Long) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.removeReminder(reminderId, source = "app")
                scheduler.cancelReminder(reminderId)
                ReminderNotifications.cancelReminderNotification(app, reminderId)
            }
            postMessage("Reminder removed")
            refreshAll()
        }
    }

    fun scheduleReminderChoice(reminderId: Long, choice: String, customDt: ZonedDateTime? = null) {
        viewModelScope.launch {
            val target = withContext(Dispatchers.IO) {
                val now = TimeUtil.nowLocal()
                val updated = when (choice) {
                    "10m" -> db.snoozeOrRescheduleReminder(reminderId, now.plusMinutes(10), "app", now)
                    "1h" -> db.snoozeOrRescheduleReminder(reminderId, now.plusHours(1), "app", now)
                    "tomorrow" -> db.moveReminderToNextDay(reminderId, now)
                    "today" -> db.moveReminderToToday(reminderId, now)
                    "custom" -> if (customDt != null) {
                        db.snoozeOrRescheduleReminder(reminderId, customDt, "app", now)
                    } else null
                    else -> null
                }
                if (updated != null) {
                    ReminderNotifications.cancelReminderNotification(app, reminderId)
                    scheduler.scheduleReminder(updated)
                }
                updated
            }
            if (target != null) {
                postMessage("Next reminder: ${TimeUtil.formatFireAtShort(target.fireAt)}")
            }
            refreshAll()
        }
    }

    // ------------------------------------------------------------ Templates

    fun saveTemplate(id: Long?, name: String, category: String, tasks: List<TemplateTaskSpec>) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.saveTemplate(id, name, category, tasks)
            }
            postMessage(if (id == null) "Template created" else "Template updated")
            refreshAll()
        }
    }

    fun deleteTemplate(id: Long) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                db.deleteTemplate(id)
            }
            postMessage("Template deleted")
            refreshAll()
        }
    }

    fun applyTemplate(templateId: Long, targetDate: LocalDate) {
        viewModelScope.launch {
            val (created, skipped) = withContext(Dispatchers.IO) {
                val res = db.applyTemplateToDate(templateId, targetDate)
                scheduler.rescheduleAll()
                res
            }
            val msg = if (skipped > 0) {
                "Added $created task(s), skipped $skipped duplicate(s)"
            } else {
                "Added $created task(s) to ${TimeUtil.formatDateShort(targetDate.toString())}"
            }
            postMessage(msg)
            refreshAll()
        }
    }

    // ------------------------------------------------------------ Settings / Sample / Backup

    fun updateSettings(updated: AppSettings) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                settingsStore.save(updated)
                scheduler.rescheduleAll()
            }
            postMessage("Settings saved")
            refreshAll()
        }
    }

    fun loadSampleDay() {
        viewModelScope.launch {
            val added = withContext(Dispatchers.IO) {
                val count = db.loadSampleDay()
                scheduler.rescheduleAll()
                count
            }
            postMessage(if (added > 0) "Loaded $added sample items" else "Sample items already present")
            refreshAll()
        }
    }

    fun exportBackupToUri(uri: Uri) {
        viewModelScope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching {
                    val json = db.exportJson(settingsStore.load())
                    app.contentResolver.openOutputStream(uri)?.use { out ->
                        out.write(json.toByteArray(Charsets.UTF_8))
                        out.flush()
                    } ?: error("Cannot open output stream")
                }.isSuccess
            }
            postMessage(if (ok) "Backup exported successfully" else "Backup export failed")
        }
    }

    private fun postMessage(msg: String) {
        _state.update { it.copy(statusMessage = msg) }
    }
}
