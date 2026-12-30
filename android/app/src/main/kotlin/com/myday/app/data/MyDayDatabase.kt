package com.myday.app.data

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import com.myday.app.domain.AppConstants
import com.myday.app.domain.AppSettings
import com.myday.app.domain.BriefRecord
import com.myday.app.domain.ReminderDraft
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskDraft
import com.myday.app.domain.TaskOccurrence
import com.myday.app.domain.TaskRecord
import com.myday.app.domain.TemplateRecord
import com.myday.app.domain.TemplateTaskSpec
import com.myday.app.domain.TimeUtil
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZonedDateTime

class MyDayDatabase(context: Context) : SQLiteOpenHelper(
    context.applicationContext,
    DB_NAME,
    null,
    DB_VERSION,
) {
    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.setForeignKeyConstraintsEnabled(true)
        db.enableWriteAheadLogging()
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL,
                start_time TEXT,
                priority TEXT NOT NULL DEFAULT 'normal',
                important INTEGER NOT NULL DEFAULT 0,
                task_type TEXT NOT NULL DEFAULT 'Task',
                call_person TEXT NOT NULL DEFAULT '',
                call_phone TEXT NOT NULL DEFAULT '',
                repeat_mode TEXT NOT NULL DEFAULT 'once',
                reminder_mode TEXT NOT NULL DEFAULT 'none',
                custom_minutes INTEGER NOT NULL DEFAULT 0,
                reminder_custom_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT '',
                series_id TEXT,
                is_paused INTEGER NOT NULL DEFAULT 0,
                reminder_behavior TEXT NOT NULL DEFAULT 'one_time',
                is_compulsory INTEGER NOT NULL DEFAULT 1,
                warn_10m_before INTEGER NOT NULL DEFAULT 0,
                notify_at_time INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS task_instances (
                task_id INTEGER NOT NULL,
                occurrence_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                completed_at TEXT,
                PRIMARY KEY (task_id, occurrence_date),
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                occurrence_date TEXT,
                title TEXT NOT NULL,
                call_person TEXT NOT NULL DEFAULT '',
                call_phone TEXT NOT NULL DEFAULT '',
                important INTEGER NOT NULL DEFAULT 0,
                behavior TEXT NOT NULL DEFAULT 'one_time',
                status TEXT NOT NULL DEFAULT 'waiting',
                fire_at TEXT NOT NULL,
                base_fire_at TEXT NOT NULL,
                last_fired_at TEXT,
                fired_count INTEGER NOT NULL DEFAULT 0,
                step_seq INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Work',
                notes TEXT NOT NULL DEFAULT '',
                item_kind TEXT NOT NULL DEFAULT 'reminder',
                notify_stage TEXT NOT NULL DEFAULT 'main',
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS reminder_keys (
                key TEXT PRIMARY KEY,
                fired_at TEXT NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS reminder_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                occurrence_date TEXT,
                title TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                channel TEXT NOT NULL DEFAULT 'android-notification',
                fired_at TEXT NOT NULL,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Custom',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT '',
                tasks_json TEXT NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS brief_state (
                kind TEXT PRIMARY KEY,
                last_shown TEXT NOT NULL,
                popup_sent_date TEXT NOT NULL DEFAULT ''
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS briefs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                brief_date TEXT NOT NULL DEFAULT '',
                shown_at TEXT NOT NULL,
                content_json TEXT NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due_date)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_instances_date ON task_instances(occurrence_date)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_reminders_status_fire ON reminders(status, fire_at)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_reminders_task ON reminders(task_id, occurrence_date)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_history_fired ON reminder_history(fired_at)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        onCreate(db)
    }

    // ------------------------------------------------------------ Tasks CRUD

    @Synchronized
    fun createTask(draft: TaskDraft, now: ZonedDateTime = TimeUtil.nowLocal()): TaskRecord {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val cleanTitle = draft.title.trim().ifEmpty { "Untitled task" }
        val cv = ContentValues().apply {
            put("title", cleanTitle)
            put("notes", draft.notes.trim())
            put("due_date", draft.dueDate.trim())
            put("start_time", draft.startTime?.trim()?.takeIf { it.isNotEmpty() })
            put("priority", draft.priority)
            put("important", if (draft.important) 1 else 0)
            put("task_type", draft.taskType)
            put("call_person", draft.callPerson.trim())
            put("call_phone", draft.callPhone.trim())
            put("repeat_mode", draft.repeatMode)
            put("reminder_mode", draft.reminderMode)
            put("custom_minutes", draft.customMinutes.coerceAtLeast(0))
            put("created_at", stamp)
            put("updated_at", stamp)
            put("is_paused", 0)
            put("reminder_behavior", draft.reminderBehavior)
            put("is_compulsory", 1)
            put("warn_10m_before", if (draft.warn10mBefore) 1 else 0)
            put("notify_at_time", if (draft.notifyAtTime) 1 else 0)
        }
        val id = db.insertOrThrow("tasks", null, cv)
        val task = getTaskById(id)!!
        syncTaskRemindersForDate(db, task, task.dueDate, stamp, forceReschedule = true)
        return task
    }

    @Synchronized
    fun updateTask(draft: TaskDraft, now: ZonedDateTime = TimeUtil.nowLocal()): TaskRecord {
        val taskId = requireNotNull(draft.id) { "Task id required for update" }
        val db = writableDatabase
        val oldTask = getTaskById(taskId) ?: error("Task $taskId not found")
        val stamp = TimeUtil.formatIsoLocal(now)
        val cleanTitle = draft.title.trim().ifEmpty { "Untitled task" }
        db.beginTransaction()
        try {
            val cv = ContentValues().apply {
                put("title", cleanTitle)
                put("notes", draft.notes.trim())
                put("due_date", draft.dueDate.trim())
                put("start_time", draft.startTime?.trim()?.takeIf { it.isNotEmpty() })
                put("priority", draft.priority)
                put("important", if (draft.important) 1 else 0)
                put("task_type", draft.taskType)
                put("call_person", draft.callPerson.trim())
                put("call_phone", draft.callPhone.trim())
                put("repeat_mode", draft.repeatMode)
                put("reminder_mode", draft.reminderMode)
                put("custom_minutes", draft.customMinutes.coerceAtLeast(0))
                put("reminder_behavior", draft.reminderBehavior)
                put("warn_10m_before", if (draft.warn10mBefore) 1 else 0)
                put("notify_at_time", if (draft.notifyAtTime) 1 else 0)
                put("updated_at", stamp)
            }
            db.update("tasks", cv, "id = ?", arrayOf(taskId.toString()))
            val newTask = getTaskById(taskId)!!
            if (oldTask.dueDate != newTask.dueDate && newTask.repeatMode == AppConstants.REPEAT_ONCE) {
                db.delete(
                    "reminders",
                    "task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')",
                    arrayOf(taskId.toString(), oldTask.dueDate),
                )
            }
            val needsNotify = newTask.reminderMode != AppConstants.REMINDER_NONE ||
                newTask.notifyAtTime || newTask.warn10mBefore
            if (!needsNotify) {
                cancelTaskRemindersInternal(db, taskId, null, "Task reminder removed", stamp)
            } else if (!newTask.isPaused) {
                syncTaskRemindersForDate(db, newTask, newTask.dueDate, stamp, forceReschedule = true)
            }
            db.setTransactionSuccessful()
            return newTask
        } finally {
            db.endTransaction()
        }
    }

    @Synchronized
    fun deleteTask(taskId: Long, now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        db.beginTransaction()
        try {
            cancelTaskRemindersInternal(db, taskId, null, "Task deleted", stamp)
            val detach = ContentValues().apply { putNull("task_id") }
            db.update("reminder_history", detach, "task_id = ?", arrayOf(taskId.toString()))
            db.delete("tasks", "id = ?", arrayOf(taskId.toString()))
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    @Synchronized
    fun setTaskPaused(taskId: Long, paused: Boolean, now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val cv = ContentValues().apply {
            put("is_paused", if (paused) 1 else 0)
            put("updated_at", stamp)
        }
        db.update("tasks", cv, "id = ?", arrayOf(taskId.toString()))
        val task = getTaskById(taskId) ?: return
        if (paused) {
            cancelTaskRemindersInternal(db, taskId, null, "Daily task paused", stamp)
        } else {
            nextOccurrenceDate(task, now.toLocalDate())?.let { nextDate ->
                syncTaskRemindersForDate(db, task, nextDate, stamp, forceReschedule = true)
            }
        }
    }

    @Synchronized
    fun moveTaskToDate(taskId: Long, targetDate: String, now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val oldTask = getTaskById(taskId) ?: return
        db.beginTransaction()
        try {
            val cv = ContentValues().apply {
                put("due_date", targetDate)
                put("updated_at", stamp)
            }
            db.update("tasks", cv, "id = ?", arrayOf(taskId.toString()))
            db.delete(
                "task_instances",
                "task_id = ? AND occurrence_date = ? AND status != 'done'",
                arrayOf(taskId.toString(), oldTask.dueDate),
            )
            db.delete(
                "reminders",
                "task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')",
                arrayOf(taskId.toString(), oldTask.dueDate),
            )
            val newTask = getTaskById(taskId)!!
            if (!newTask.isPaused) {
                syncTaskRemindersForDate(db, newTask, targetDate, stamp, forceReschedule = true)
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    @Synchronized
    fun getTaskById(taskId: Long): TaskRecord? {
        readableDatabase.rawQuery("SELECT * FROM tasks WHERE id = ?", arrayOf(taskId.toString())).use { c ->
            return if (c.moveToFirst()) c.toTaskRecord() else null
        }
    }

    @Synchronized
    fun getAllRepeatingTasks(): List<TaskRecord> {
        val list = mutableListOf<TaskRecord>()
        readableDatabase.rawQuery(
            "SELECT * FROM tasks WHERE repeat_mode != 'once' ORDER BY is_paused ASC, CASE WHEN start_time IS NULL THEN 1 ELSE 0 END, start_time ASC, title COLLATE NOCASE ASC",
            null,
        ).use { c ->
            while (c.moveToNext()) list.add(c.toTaskRecord())
        }
        return list
    }

    @Synchronized
    fun getTasksForDate(day: LocalDate): List<TaskOccurrence> {
        val targetStr = day.toString()
        val tasks = mutableListOf<TaskRecord>()
        readableDatabase.rawQuery(
            """
            SELECT * FROM tasks
            WHERE is_paused = 0
              AND ((repeat_mode = 'once' AND due_date = ?) OR (repeat_mode != 'once' AND due_date <= ?))
            """.trimIndent(),
            arrayOf(targetStr, targetStr),
        ).use { c ->
            while (c.moveToNext()) tasks.add(c.toTaskRecord())
        }

        val instMap = mutableMapOf<Long, Pair<String, String?>>()
        readableDatabase.rawQuery(
            "SELECT task_id, status, completed_at FROM task_instances WHERE occurrence_date = ?",
            arrayOf(targetStr),
        ).use { c ->
            while (c.moveToNext()) {
                val tid = c.getLong(0)
                val status = c.getString(1) ?: "open"
                val completedAt = if (c.isNull(2)) null else c.getString(2)
                instMap[tid] = status to completedAt
            }
        }

        return tasks.filter { TimeUtil.occursOn(it, day) }
            .map { task ->
                val inst = instMap[task.id]
                val status = when (inst?.first) {
                    "done", "skipped" -> inst.first
                    else -> "open"
                }
                TaskOccurrence(
                    task = task,
                    occurrenceDate = targetStr,
                    status = status,
                    completedAt = if (status == "done") inst?.second else null,
                )
            }
            .sortedWith(
                compareBy<TaskOccurrence>(
                    { if (it.isDone) 1 else if (it.isSkipped) 2 else 0 },
                    { if (it.task.startTime == null) 1 else 0 },
                    { it.task.startTime ?: "99:99" },
                    { -AppConstants.priorityRank(it.task.priority) },
                    { if (it.task.important) 0 else 1 },
                    { it.task.id },
                )
            )
    }

    @Synchronized
    fun getPendingPastTasks(today: LocalDate = TimeUtil.todayLocal()): List<TaskOccurrence> {
        val list = mutableListOf<TaskOccurrence>()
        readableDatabase.rawQuery(
            """
            SELECT t.* FROM tasks t
            LEFT JOIN task_instances ti
              ON ti.task_id = t.id AND ti.occurrence_date = t.due_date
            WHERE t.repeat_mode = 'once'
              AND t.due_date < ?
              AND COALESCE(ti.status, 'open') NOT IN ('done', 'skipped')
            ORDER BY t.due_date ASC, CASE WHEN t.start_time IS NULL THEN 1 ELSE 0 END, t.start_time ASC, t.id ASC
            """.trimIndent(),
            arrayOf(today.toString()),
        ).use { c ->
            while (c.moveToNext()) {
                val task = c.toTaskRecord()
                list.add(TaskOccurrence(task = task, occurrenceDate = task.dueDate, status = "open"))
            }
        }
        return list
    }

    @Synchronized
    fun getTaskDatesInMonth(year: Int, month: Int): Map<String, Int> {
        val first = LocalDate.of(year, month, 1)
        val last = first.withDayOfMonth(first.lengthOfMonth())
        val counts = mutableMapOf<String, Int>()
        var d = first
        while (!d.isAfter(last)) {
            val openCount = getTasksForDate(d).count { it.isOpen }
            if (openCount > 0) counts[d.toString()] = openCount
            d = d.plusDays(1)
        }
        return counts
    }

    @Synchronized
    fun setOccurrenceDone(
        taskId: Long,
        occurrenceDate: String,
        done: Boolean,
        source: String = "app",
        now: ZonedDateTime = TimeUtil.nowLocal(),
    ) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        db.beginTransaction()
        try {
            if (done) {
                db.execSQL(
                    """
                    INSERT INTO task_instances (task_id, occurrence_date, status, completed_at)
                    VALUES (?, ?, 'done', ?)
                    ON CONFLICT(task_id, occurrence_date)
                    DO UPDATE SET status = 'done', completed_at = excluded.completed_at
                    """.trimIndent(),
                    arrayOf<Any>(taskId, occurrenceDate, stamp),
                )
                val title = getTaskById(taskId)?.title ?: ""
                logHistory(db, taskId, occurrenceDate, title, "Completed", "Completed ($source)", source, stamp)
                cancelTaskRemindersInternal(db, taskId, occurrenceDate, "Task completed", stamp)
            } else {
                db.delete(
                    "task_instances",
                    "task_id = ? AND occurrence_date = ?",
                    arrayOf(taskId.toString(), occurrenceDate),
                )
                val cv = ContentValues().apply {
                    put("status", AppConstants.REMINDER_STATUS_WAITING)
                    putNull("completed_at")
                    put("updated_at", stamp)
                }
                db.update(
                    "reminders",
                    cv,
                    "task_id = ? AND occurrence_date = ? AND status = ? AND fired_count = 0",
                    arrayOf(taskId.toString(), occurrenceDate, AppConstants.REMINDER_STATUS_CANCELLED),
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    @Synchronized
    fun skipOccurrence(taskId: Long, occurrenceDate: String, now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        db.execSQL(
            """
            INSERT INTO task_instances (task_id, occurrence_date, status, completed_at)
            VALUES (?, ?, 'skipped', NULL)
            ON CONFLICT(task_id, occurrence_date)
            DO UPDATE SET status = 'skipped', completed_at = NULL
            """.trimIndent(),
            arrayOf<Any>(taskId, occurrenceDate),
        )
        cancelTaskRemindersInternal(db, taskId, occurrenceDate, "Task skipped", stamp)
    }

    @Synchronized
    fun getCompletedHistory(search: String = "", fromDate: LocalDate? = null): List<TaskOccurrence> {
        val args = mutableListOf<String>()
        val where = StringBuilder("ti.status = 'done'")
        if (fromDate != null) {
            where.append(" AND ti.occurrence_date >= ?")
            args.add(fromDate.toString())
        }
        val cleanSearch = search.trim()
        if (cleanSearch.isNotEmpty()) {
            where.append(" AND (t.title LIKE ? OR t.notes LIKE ? OR t.call_person LIKE ?)")
            val like = "%$cleanSearch%"
            args.add(like); args.add(like); args.add(like)
        }
        val result = mutableListOf<TaskOccurrence>()
        readableDatabase.rawQuery(
            """
            SELECT t.*, ti.occurrence_date, ti.completed_at
            FROM task_instances ti
            JOIN tasks t ON t.id = ti.task_id
            WHERE $where
            ORDER BY ti.occurrence_date DESC, ti.completed_at DESC, t.id DESC
            """.trimIndent(),
            args.toTypedArray(),
        ).use { c ->
            while (c.moveToNext()) {
                val task = c.toTaskRecord()
                val occDate = c.getString(c.getColumnIndexOrThrow("occurrence_date"))
                val completedAt = c.getColumnIndexOrThrow("completed_at").let { if (c.isNull(it)) null else c.getString(it) }
                result.add(TaskOccurrence(task, occDate, "done", completedAt))
            }
        }
        return result
    }

    // -------------------------------------------------------- Reminders CRUD

    @Synchronized
    fun createReminder(draft: ReminderDraft, now: ZonedDateTime = TimeUtil.nowLocal()): ReminderRecord {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val fireDt = TimeUtil.combineLocal(draft.date, draft.time)
        val fireIso = TimeUtil.formatIsoLocal(fireDt)
        val cv = ContentValues().apply {
            putNull("task_id")
            put("occurrence_date", draft.date)
            put("title", draft.title.trim().ifEmpty { "Reminder" })
            put("call_person", draft.callPerson.trim())
            put("call_phone", draft.callPhone.trim())
            put("important", if (draft.important) 1 else 0)
            put("behavior", draft.behavior)
            put("status", AppConstants.REMINDER_STATUS_WAITING)
            put("fire_at", fireIso)
            put("base_fire_at", fireIso)
            put("fired_count", 0)
            put("step_seq", 0)
            put("created_at", stamp)
            put("updated_at", stamp)
            put("category", draft.category)
            put("notes", draft.notes.trim())
            put("item_kind", AppConstants.REMINDER_ITEM_KIND_REMINDER)
            put("notify_stage", AppConstants.REMINDER_STAGE_MAIN)
        }
        val id = db.insertOrThrow("reminders", null, cv)
        return getReminderById(id)!!
    }

    @Synchronized
    fun updateReminder(draft: ReminderDraft, now: ZonedDateTime = TimeUtil.nowLocal()): ReminderRecord {
        val id = requireNotNull(draft.id) { "Reminder id required" }
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val fireIso = TimeUtil.formatIsoLocal(TimeUtil.combineLocal(draft.date, draft.time))
        val existing = getReminderById(id) ?: error("Reminder $id not found")
        val cv = ContentValues().apply {
            put("title", draft.title.trim().ifEmpty { "Reminder" })
            put("category", draft.category)
            put("notes", draft.notes.trim())
            put("call_person", draft.callPerson.trim())
            put("call_phone", draft.callPhone.trim())
            put("important", if (draft.important) 1 else 0)
            put("behavior", draft.behavior)
            put("occurrence_date", draft.date)
            put("fire_at", fireIso)
            put("base_fire_at", fireIso)
            put("status", AppConstants.REMINDER_STATUS_WAITING)
            put("step_seq", existing.stepSeq + 1)
            put("updated_at", stamp)
        }
        db.update("reminders", cv, "id = ?", arrayOf(id.toString()))
        return getReminderById(id)!!
    }

    @Synchronized
    fun deleteReminder(reminderId: Long) {
        writableDatabase.delete("reminders", "id = ?", arrayOf(reminderId.toString()))
    }

    @Synchronized
    fun getReminderById(reminderId: Long): ReminderRecord? {
        readableDatabase.rawQuery("SELECT * FROM reminders WHERE id = ?", arrayOf(reminderId.toString())).use { c ->
            return if (c.moveToFirst()) c.toReminderRecord() else null
        }
    }

    @Synchronized
    fun listActiveReminders(standaloneOnly: Boolean = false): List<ReminderRecord> {
        val filter = if (standaloneOnly) "AND item_kind = 'reminder'" else ""
        val list = mutableListOf<ReminderRecord>()
        readableDatabase.rawQuery(
            """
            SELECT * FROM reminders
            WHERE status IN ('waiting', 'waiting_choice') $filter
            ORDER BY CASE WHEN status = 'waiting_choice' THEN 0 ELSE 1 END, fire_at ASC, id ASC
            """.trimIndent(),
            null,
        ).use { c ->
            while (c.moveToNext()) list.add(c.toReminderRecord())
        }
        return list
    }

    @Synchronized
    fun listWaitingChoiceReminders(): List<ReminderRecord> =
        listActiveReminders(standaloneOnly = true).filter { it.status == AppConstants.REMINDER_STATUS_WAITING_CHOICE }

    @Synchronized
    fun listRemindersForDate(day: LocalDate, standaloneOnly: Boolean = true): List<ReminderRecord> {
        val prefix = day.toString()
        return listActiveReminders(standaloneOnly).filter { it.fireAt.startsWith(prefix) }
    }

    @Synchronized
    fun getPendingPastReminders(today: LocalDate = TimeUtil.todayLocal()): List<ReminderRecord> {
        val todayStr = today.toString()
        return listActiveReminders(standaloneOnly = true).filter { it.fireAt.take(10) < todayStr }
    }

    @Synchronized
    fun getReminderDatesInMonth(year: Int, month: Int): Map<String, Int> {
        val prefix = String.format(java.util.Locale.US, "%04d-%02d-", year, month)
        return listActiveReminders(standaloneOnly = true)
            .filter { it.fireAt.startsWith(prefix) }
            .groupingBy { it.fireAt.take(10) }
            .eachCount()
    }

    @Synchronized
    fun listCompletedReminders(search: String = "", fromDate: LocalDate? = null): List<ReminderRecord> {
        val args = mutableListOf<String>()
        val where = StringBuilder("item_kind = 'reminder' AND status IN ('done', 'removed')")
        if (fromDate != null) {
            where.append(" AND substr(COALESCE(last_fired_at, completed_at, fire_at), 1, 10) >= ?")
            args.add(fromDate.toString())
        }
        val clean = search.trim()
        if (clean.isNotEmpty()) {
            where.append(" AND (title LIKE ? OR notes LIKE ? OR call_person LIKE ?)")
            val like = "%$clean%"
            args.add(like); args.add(like); args.add(like)
        }
        val list = mutableListOf<ReminderRecord>()
        readableDatabase.rawQuery(
            "SELECT * FROM reminders WHERE $where ORDER BY COALESCE(last_fired_at, completed_at, fire_at) DESC, id DESC",
            args.toTypedArray(),
        ).use { c ->
            while (c.moveToNext()) list.add(c.toReminderRecord())
        }
        return list
    }

    @Synchronized
    fun markReminderFired(
        reminderId: Long,
        expectedStepSeq: Int,
        now: ZonedDateTime = TimeUtil.nowLocal(),
    ): ReminderRecord? {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        db.beginTransaction()
        try {
            val rem = getReminderById(reminderId) ?: return null
            if (rem.status != AppConstants.REMINDER_STATUS_WAITING || rem.stepSeq != expectedStepSeq) {
                return null
            }
            // Verify linked task is still open and not paused
            if (rem.taskId != null && rem.occurrenceDate != null) {
                val t = getTaskById(rem.taskId)
                val instDone = isOccurrenceDoneOrSkipped(db, rem.taskId, rem.occurrenceDate)
                if (t == null || t.isPaused || instDone) {
                    val cv = ContentValues().apply {
                        put("status", AppConstants.REMINDER_STATUS_CANCELLED)
                        put("completed_at", stamp)
                        put("updated_at", stamp)
                    }
                    db.update("reminders", cv, "id = ?", arrayOf(reminderId.toString()))
                    db.setTransactionSuccessful()
                    return null
                }
            }

            val dedupeKey = "rem2:$reminderId:s$expectedStepSeq"
            db.rawQuery("SELECT 1 FROM reminder_keys WHERE key = ?", arrayOf(dedupeKey)).use { c ->
                if (c.moveToFirst()) return null
            }
            db.execSQL(
                "INSERT INTO reminder_keys (key, fired_at) VALUES (?, ?)",
                arrayOf(dedupeKey, stamp),
            )

            val newStatus = when {
                rem.itemKind == AppConstants.REMINDER_ITEM_KIND_TASK_NOTIFY -> AppConstants.REMINDER_STATUS_REMOVED
                rem.behavior == AppConstants.REMINDER_BEHAVIOR_ASK_NEXT -> AppConstants.REMINDER_STATUS_WAITING_CHOICE
                else -> AppConstants.REMINDER_STATUS_REMOVED
            }
            val cv = ContentValues().apply {
                put("status", newStatus)
                put("last_fired_at", stamp)
                put("fired_count", rem.firedCount + 1)
                if (newStatus == AppConstants.REMINDER_STATUS_REMOVED) put("completed_at", stamp)
                put("updated_at", stamp)
            }
            db.update("reminders", cv, "id = ?", arrayOf(reminderId.toString()))
            logHistory(
                db,
                rem.taskId,
                rem.occurrenceDate,
                rem.title,
                if (newStatus == AppConstants.REMINDER_STATUS_WAITING_CHOICE) "Waiting choice" else "Sent",
                "Notification shown",
                "android-notification",
                stamp,
            )
            db.setTransactionSuccessful()
            return rem.copy(status = newStatus, lastFiredAt = stamp, firedCount = rem.firedCount + 1)
        } finally {
            db.endTransaction()
        }
    }

    @Synchronized
    fun markReminderDone(reminderId: Long, source: String = "app", now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val rem = getReminderById(reminderId) ?: return
        if (rem.itemKind == AppConstants.REMINDER_ITEM_KIND_TASK_NOTIFY && rem.taskId != null && rem.occurrenceDate != null) {
            setOccurrenceDone(rem.taskId, rem.occurrenceDate, done = true, source = source, now = now)
            return
        }
        val cv = ContentValues().apply {
            put("status", AppConstants.REMINDER_STATUS_DONE)
            put("completed_at", stamp)
            put("updated_at", stamp)
        }
        db.update("reminders", cv, "id = ?", arrayOf(reminderId.toString()))
        logHistory(db, rem.taskId, rem.occurrenceDate, rem.title, "Done", "Marked done ($source)", source, stamp)
    }

    @Synchronized
    fun removeReminder(reminderId: Long, source: String = "app", now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val rem = getReminderById(reminderId) ?: return
        val cv = ContentValues().apply {
            put("status", AppConstants.REMINDER_STATUS_REMOVED)
            put("completed_at", stamp)
            put("updated_at", stamp)
        }
        db.update("reminders", cv, "id = ?", arrayOf(reminderId.toString()))
        logHistory(db, rem.taskId, rem.occurrenceDate, rem.title, "Removed", "Removed ($source)", source, stamp)
    }

    @Synchronized
    fun snoozeOrRescheduleReminder(
        reminderId: Long,
        targetDt: ZonedDateTime,
        source: String = "app",
        now: ZonedDateTime = TimeUtil.nowLocal(),
    ): ReminderRecord? {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val rem = getReminderById(reminderId) ?: return null
        val targetIso = TimeUtil.formatIsoLocal(targetDt)
        val cv = ContentValues().apply {
            put("status", AppConstants.REMINDER_STATUS_WAITING)
            put("fire_at", targetIso)
            put("occurrence_date", targetDt.toLocalDate().toString())
            put("step_seq", rem.stepSeq + 1)
            putNull("completed_at")
            put("updated_at", stamp)
        }
        db.update("reminders", cv, "id = ?", arrayOf(reminderId.toString()))
        logHistory(
            db,
            rem.taskId,
            targetDt.toLocalDate().toString(),
            rem.title,
            "Rescheduled",
            "Set for ${TimeUtil.formatFireAtShort(targetIso)} ($source)",
            source,
            stamp,
        )
        return getReminderById(reminderId)
    }

    @Synchronized
    fun moveReminderToNextDay(reminderId: Long, now: ZonedDateTime = TimeUtil.nowLocal()): ReminderRecord? {
        val rem = getReminderById(reminderId) ?: return null
        val prevDt = TimeUtil.parseIsoLocal(rem.baseFireAt) ?: TimeUtil.parseIsoLocal(rem.fireAt) ?: now
        val baseDate = maxOf(prevDt.toLocalDate(), now.toLocalDate())
        val target = TimeUtil.combineLocal(baseDate.plusDays(1), prevDt.toLocalTime())
        return snoozeOrRescheduleReminder(reminderId, target, source = "app", now = now)
    }

    @Synchronized
    fun moveReminderToToday(reminderId: Long, now: ZonedDateTime = TimeUtil.nowLocal()): ReminderRecord? {
        val rem = getReminderById(reminderId) ?: return null
        val prevDt = TimeUtil.parseIsoLocal(rem.baseFireAt) ?: TimeUtil.parseIsoLocal(rem.fireAt) ?: now
        val candidate = TimeUtil.combineLocal(now.toLocalDate(), prevDt.toLocalTime())
        val target = if (candidate.isBefore(now)) now.plusMinutes(10) else candidate
        return snoozeOrRescheduleReminder(reminderId, target, source = "app", now = now)
    }

    @Synchronized
    fun ensureUpcomingTaskReminders(now: ZonedDateTime = TimeUtil.nowLocal()) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val today = now.toLocalDate()
        val tasks = mutableListOf<TaskRecord>()
        readableDatabase.rawQuery("SELECT * FROM tasks WHERE is_paused = 0", null).use { c ->
            while (c.moveToNext()) tasks.add(c.toTaskRecord())
        }
        tasks.forEach { task ->
            val needsNotify = task.reminderMode != AppConstants.REMINDER_NONE ||
                task.notifyAtTime || task.warn10mBefore
            if (!needsNotify) return@forEach
            val nextDate = nextOccurrenceDate(task, today) ?: return@forEach
            if (!isOccurrenceDoneOrSkipped(db, task.id, nextDate)) {
                syncTaskRemindersForDate(db, task, nextDate, stamp, forceReschedule = false)
            }
        }
    }

    // -------------------------------------------------------- Templates CRUD

    @Synchronized
    fun listTemplates(): List<TemplateRecord> {
        val list = mutableListOf<TemplateRecord>()
        readableDatabase.rawQuery(
            "SELECT * FROM templates ORDER BY category ASC, name COLLATE NOCASE ASC",
            null,
        ).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(c.getColumnIndexOrThrow("id"))
                val name = c.getString(c.getColumnIndexOrThrow("name"))
                val category = c.getString(c.getColumnIndexOrThrow("category"))
                val createdAt = c.getString(c.getColumnIndexOrThrow("created_at"))
                val updatedAt = c.getString(c.getColumnIndexOrThrow("updated_at"))
                val json = c.getString(c.getColumnIndexOrThrow("tasks_json"))
                list.add(TemplateRecord(id, name, category, createdAt, updatedAt, decodeTemplateTasks(json)))
            }
        }
        return list
    }

    @Synchronized
    fun saveTemplate(
        id: Long?,
        name: String,
        category: String,
        tasks: List<TemplateTaskSpec>,
        now: ZonedDateTime = TimeUtil.nowLocal(),
    ) {
        val db = writableDatabase
        val stamp = TimeUtil.formatIsoLocal(now)
        val cv = ContentValues().apply {
            put("name", name.trim().ifEmpty { "Template" })
            put("category", category)
            put("updated_at", stamp)
            put("tasks_json", encodeTemplateTasks(tasks))
        }
        if (id == null) {
            cv.put("created_at", stamp)
            db.insertOrThrow("templates", null, cv)
        } else {
            db.update("templates", cv, "id = ?", arrayOf(id.toString()))
        }
    }

    @Synchronized
    fun deleteTemplate(id: Long) {
        writableDatabase.delete("templates", "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun applyTemplateToDate(templateId: Long, targetDate: LocalDate, now: ZonedDateTime = TimeUtil.nowLocal()): Pair<Int, Int> {
        val template = listTemplates().firstOrNull { it.id == templateId } ?: return 0 to 0
        val existingTitles = getTasksForDate(targetDate).map { it.task.title.lowercase() }.toMutableSet()
        var created = 0
        var skipped = 0
        for (spec in template.tasks) {
            val key = spec.title.trim().lowercase()
            if (key.isEmpty() || key in existingTitles) {
                skipped++
                continue
            }
            createTask(
                TaskDraft(
                    title = spec.title,
                    notes = spec.notes,
                    dueDate = targetDate.toString(),
                    startTime = spec.startTime,
                    priority = spec.priority,
                    important = spec.important,
                    taskType = spec.taskType,
                    callPerson = spec.callPerson,
                    callPhone = spec.callPhone,
                    repeatMode = AppConstants.REPEAT_ONCE,
                    reminderMode = spec.reminderMode,
                    customMinutes = spec.customMinutes,
                    warn10mBefore = spec.warn10mBefore,
                    notifyAtTime = spec.notifyAtTime,
                ),
                now = now,
            )
            existingTitles.add(key)
            created++
        }
        return created to skipped
    }

    // -------------------------------------------------------- Briefs & Export

    @Synchronized
    fun buildBriefContent(kind: String, now: ZonedDateTime = TimeUtil.nowLocal()): Pair<String, String> {
        val today = now.toLocalDate()
        val todayOccs = getTasksForDate(today)
        val pendingOccs = getPendingPastTasks(today)
        val pendingPastRems = getPendingPastReminders(today)
        val waitingRems = listWaitingChoiceReminders()
        val attentionRems = (pendingPastRems + waitingRems).distinctBy { it.id }
        val todayRems = listRemindersForDate(today)

        return if (kind == "morning") {
            val scheduled = todayOccs.filter { !it.isSkipped }
            val openToday = scheduled.filter { it.isOpen }
            val calls = openToday.count { it.task.taskType == AppConstants.TYPE_CALL }
            val focus = openToday.minByOrNull {
                val imp = if (it.task.important) 0 else 1
                val prio = -AppConstants.priorityRank(it.task.priority)
                "$imp:$prio:${it.task.startTime ?: "99:99"}"
            } ?: pendingOccs.firstOrNull()
            val focusLine = if (focus != null) {
                val t = if (focus.task.startTime != null) " at ${TimeUtil.formatTime12h(focus.task.startTime)}" else ""
                "${focus.task.title}$t"
            } else {
                "No open tasks yet"
            }
            val remNote = if (attentionRems.isNotEmpty()) {
                " · ${attentionRems.size} reminder(s) needing action"
            } else {
                ""
            }
            "My Day — Morning brief" to
                "${openToday.size} compulsory task(s) today (${scheduled.size} total) · ${todayRems.size} reminder(s) · $calls call(s) · ${pendingOccs.size} overdue$remNote. Focus: $focusLine."
        } else {
            val scheduled = todayOccs.filter { !it.isSkipped }
            val done = scheduled.count { it.isDone }
            val open = scheduled.count { it.isOpen }
            val overdue = scheduled.count { occ ->
                occ.isOpen && (occ.task.startTime == null || now.isAfter(TimeUtil.combineLocal(today.toString(), occ.task.startTime)))
            }
            val remNote = if (todayRems.isNotEmpty()) " · ${todayRems.size} open reminder(s) (can move to tomorrow)" else ""
            "My Day — Evening review" to
                "Compulsory tasks: $done of ${scheduled.size} done · $open still open ($overdue overdue)$remNote."
        }
    }

    @Synchronized
    fun upsertBrief(kind: String, now: ZonedDateTime = TimeUtil.nowLocal()): BriefRecord {
        val db = writableDatabase
        val dayStr = now.toLocalDate().toString()
        val shownAt = TimeUtil.formatIsoLocal(now)
        val (title, body) = buildBriefContent(kind, now)
        val json = JSONObject()
            .put("title", title)
            .put("body", body)
            .put("date", dayStr)
            .toString()

        val existingId: Long? = readableDatabase.rawQuery(
            "SELECT id FROM briefs WHERE kind = ? AND brief_date = ? ORDER BY id DESC LIMIT 1",
            arrayOf(kind, dayStr),
        ).use { c -> if (c.moveToFirst()) c.getLong(0) else null }

        val id = if (existingId != null) {
            val cv = ContentValues().apply {
                put("shown_at", shownAt)
                put("content_json", json)
            }
            db.update("briefs", cv, "id = ?", arrayOf(existingId.toString()))
            existingId
        } else {
            val cv = ContentValues().apply {
                put("kind", kind)
                put("brief_date", dayStr)
                put("shown_at", shownAt)
                put("content_json", json)
            }
            db.insertOrThrow("briefs", null, cv)
        }
        return BriefRecord(id, kind, dayStr, shownAt, title, body)
    }

    @Synchronized
    fun getBriefForDate(kind: String, day: LocalDate): BriefRecord? {
        readableDatabase.rawQuery(
            "SELECT id, kind, brief_date, shown_at, content_json FROM briefs WHERE kind = ? AND brief_date = ? ORDER BY id DESC LIMIT 1",
            arrayOf(kind, day.toString()),
        ).use { c ->
            if (!c.moveToFirst()) return null
            val obj = runCatching { JSONObject(c.getString(4)) }.getOrDefault(JSONObject())
            return BriefRecord(
                id = c.getLong(0),
                kind = c.getString(1),
                briefDate = c.getString(2),
                shownAt = c.getString(3),
                title = obj.optString("title", if (kind == "morning") "Morning Brief" else "Evening Review"),
                body = obj.optString("body", ""),
            )
        }
    }

    @Synchronized
    fun shouldSendBriefPopupToday(kind: String, today: LocalDate): Boolean {
        readableDatabase.rawQuery(
            "SELECT popup_sent_date FROM brief_state WHERE kind = ?",
            arrayOf(kind),
        ).use { c ->
            if (!c.moveToFirst()) return true
            return c.getString(0) != today.toString()
        }
    }

    @Synchronized
    fun markBriefPopupSentToday(kind: String, today: LocalDate) {
        val dayStr = today.toString()
        writableDatabase.execSQL(
            """
            INSERT INTO brief_state (kind, last_shown, popup_sent_date)
            VALUES (?, ?, ?)
            ON CONFLICT(kind) DO UPDATE SET last_shown = excluded.last_shown, popup_sent_date = excluded.popup_sent_date
            """.trimIndent(),
            arrayOf(kind, dayStr, dayStr),
        )
    }

    @Synchronized
    fun loadSampleDay(now: ZonedDateTime = TimeUtil.nowLocal()): Int {
        val today = now.toLocalDate()
        val tomorrow = today.plusDays(1)
        val existingToday = getTasksForDate(today).map { it.task.title.lowercase() }.toSet()
        val existingTmrw = getTasksForDate(tomorrow).map { it.task.title.lowercase() }.toSet()
        val samples = listOf(
            TaskDraft(
                title = "Morning planning & coffee",
                notes = "Review priorities for the day",
                dueDate = today.toString(),
                startTime = "09:00",
                priority = AppConstants.PRIORITY_NORMAL,
                taskType = AppConstants.TYPE_TASK,
                repeatMode = AppConstants.REPEAT_WEEKDAYS,
            ),
            TaskDraft(
                title = "Call electrician about inverter",
                notes = "Sample call task with one-tap dialer",
                dueDate = today.toString(),
                startTime = "11:30",
                priority = AppConstants.PRIORITY_HIGH,
                important = true,
                taskType = AppConstants.TYPE_CALL,
                callPerson = "Ramesh",
                callPhone = "+91-98000-00001",
                repeatMode = AppConstants.REPEAT_ONCE,
                reminderMode = AppConstants.REMINDER_10M,
                warn10mBefore = true,
                notifyAtTime = true,
            ),
            TaskDraft(
                title = "Evening walk",
                notes = "30 minutes outdoors",
                dueDate = today.toString(),
                startTime = "18:30",
                priority = AppConstants.PRIORITY_NORMAL,
                taskType = AppConstants.TYPE_ROUTINE,
                repeatMode = AppConstants.REPEAT_DAILY,
            ),
            TaskDraft(
                title = "Submit weekly summary",
                notes = "Prepare notes for tomorrow morning",
                dueDate = tomorrow.toString(),
                startTime = "10:00",
                priority = AppConstants.PRIORITY_NORMAL,
                taskType = AppConstants.TYPE_MEETING,
                repeatMode = AppConstants.REPEAT_ONCE,
                reminderMode = AppConstants.REMINDER_1H,
            ),
        )
        var added = 0
        for (s in samples) {
            val existing = if (s.dueDate == today.toString()) existingToday else existingTmrw
            if (s.title.lowercase() !in existing) {
                createTask(s, now)
                added++
            }
        }
        val remExists = listActiveReminders(standaloneOnly = true).any { it.title.equals("Pay electricity bill", ignoreCase = true) }
        if (!remExists) {
            createReminder(
                ReminderDraft(
                    title = "Pay electricity bill",
                    category = AppConstants.REMINDER_CATEGORY_PAYMENT,
                    notes = "Flexible reminder — can move to tomorrow anytime",
                    behavior = AppConstants.REMINDER_BEHAVIOR_ASK_NEXT,
                    date = today.toString(),
                    time = "17:00",
                ),
                now,
            )
            added++
        }
        return added
    }

    @Synchronized
    fun exportJson(settings: AppSettings, now: ZonedDateTime = TimeUtil.nowLocal()): String {
        val db = readableDatabase
        val root = JSONObject()
        root.put("exported_at", TimeUtil.formatIsoLocal(now))
        root.put("timezone", TimeUtil.localZone().id)
        root.put("tasks", tableToJsonArray(db, "SELECT * FROM tasks ORDER BY id"))
        root.put("task_instances", tableToJsonArray(db, "SELECT * FROM task_instances ORDER BY occurrence_date, task_id"))
        root.put("reminders", tableToJsonArray(db, "SELECT * FROM reminders ORDER BY id"))
        root.put("reminder_history", tableToJsonArray(db, "SELECT * FROM reminder_history ORDER BY id"))
        root.put("templates", tableToJsonArray(db, "SELECT * FROM templates ORDER BY id"))
        root.put("briefs", tableToJsonArray(db, "SELECT * FROM briefs ORDER BY id"))
        root.put(
            "settings",
            JSONObject()
                .put("notifications_on", settings.notificationsOn)
                .put("theme", settings.themeMode)
                .put("morning_brief", JSONObject().put("on", settings.morningBriefOn).put("time", settings.morningBriefTime))
                .put("evening_brief", JSONObject().put("on", settings.eveningBriefOn).put("time", settings.eveningBriefTime)),
        )
        return root.toString(2) + "\n"
    }

    // -------------------------------------------------------- Helpers

    private fun syncTaskRemindersForDate(
        db: SQLiteDatabase,
        task: TaskRecord,
        occurrenceDate: String,
        stamp: String,
        forceReschedule: Boolean,
    ) {
        if (task.isPaused) return
        // 1. Main reminder offset (or notifyAtTime)
        val mainFireDt = when {
            task.reminderMode != AppConstants.REMINDER_NONE ->
                TimeUtil.computeReminderFireAt(occurrenceDate, task.startTime, task.reminderMode, task.customMinutes, task.reminderCustomAt)
            task.notifyAtTime && !task.startTime.isNullOrBlank() ->
                TimeUtil.combineLocal(occurrenceDate, task.startTime)
            else -> null
        }
        if (mainFireDt != null) {
            upsertTaskNotifyRow(
                db = db,
                task = task,
                occurrenceDate = occurrenceDate,
                stage = AppConstants.REMINDER_STAGE_MAIN,
                fireDt = mainFireDt,
                stamp = stamp,
                forceReschedule = forceReschedule,
            )
        } else {
            db.delete(
                "reminders",
                "task_id = ? AND occurrence_date = ? AND item_kind = 'task_notify' AND notify_stage = 'main' AND status = 'waiting'",
                arrayOf(task.id.toString(), occurrenceDate),
            )
        }

        // 2. 10-minute warning notification for compulsory tasks with start time
        val warnFireDt = if (task.warn10mBefore && !task.startTime.isNullOrBlank()) {
            TimeUtil.combineLocal(occurrenceDate, task.startTime).minusMinutes(10)
        } else {
            null
        }
        if (warnFireDt != null && warnFireDt != mainFireDt) {
            upsertTaskNotifyRow(
                db = db,
                task = task,
                occurrenceDate = occurrenceDate,
                stage = AppConstants.REMINDER_STAGE_WARN_10M,
                fireDt = warnFireDt,
                stamp = stamp,
                forceReschedule = forceReschedule,
            )
        } else {
            db.delete(
                "reminders",
                "task_id = ? AND occurrence_date = ? AND item_kind = 'task_notify' AND notify_stage = 'warn_10m' AND status = 'waiting'",
                arrayOf(task.id.toString(), occurrenceDate),
            )
        }
    }

    private fun upsertTaskNotifyRow(
        db: SQLiteDatabase,
        task: TaskRecord,
        occurrenceDate: String,
        stage: String,
        fireDt: ZonedDateTime,
        stamp: String,
        forceReschedule: Boolean,
    ) {
        val fireIso = TimeUtil.formatIsoLocal(fireDt)
        val existing: Pair<Long, Int>? = db.rawQuery(
            """
            SELECT id, step_seq FROM reminders
            WHERE task_id = ? AND occurrence_date = ? AND item_kind = 'task_notify' AND notify_stage = ?
            ORDER BY id DESC LIMIT 1
            """.trimIndent(),
            arrayOf(task.id.toString(), occurrenceDate, stage),
        ).use { c -> if (c.moveToFirst()) c.getLong(0) to c.getInt(1) else null }

        if (existing == null) {
            val cv = ContentValues().apply {
                put("task_id", task.id)
                put("occurrence_date", occurrenceDate)
                put("title", task.title)
                put("call_person", task.callPerson)
                put("call_phone", task.callPhone)
                put("important", if (task.important) 1 else 0)
                put("behavior", task.reminderBehavior)
                put("status", AppConstants.REMINDER_STATUS_WAITING)
                put("fire_at", fireIso)
                put("base_fire_at", fireIso)
                put("fired_count", 0)
                put("step_seq", 0)
                put("created_at", stamp)
                put("updated_at", stamp)
                put("category", if (task.taskType == AppConstants.TYPE_CALL) AppConstants.REMINDER_CATEGORY_CALL else AppConstants.REMINDER_CATEGORY_WORK)
                put("notes", task.notes)
                put("item_kind", AppConstants.REMINDER_ITEM_KIND_TASK_NOTIFY)
                put("notify_stage", stage)
            }
            db.insert("reminders", null, cv)
        } else if (forceReschedule) {
            val cv = ContentValues().apply {
                put("title", task.title)
                put("call_person", task.callPerson)
                put("call_phone", task.callPhone)
                put("important", if (task.important) 1 else 0)
                put("behavior", task.reminderBehavior)
                put("notes", task.notes)
                put("fire_at", fireIso)
                put("base_fire_at", fireIso)
                put("status", AppConstants.REMINDER_STATUS_WAITING)
                put("step_seq", existing.second + 1)
                put("updated_at", stamp)
            }
            db.update("reminders", cv, "id = ?", arrayOf(existing.first.toString()))
        }
    }

    private fun cancelTaskRemindersInternal(
        db: SQLiteDatabase,
        taskId: Long,
        occurrenceDate: String?,
        reason: String,
        stamp: String,
    ) {
        val (sel, args) = if (occurrenceDate == null) {
            "task_id = ? AND status IN ('waiting', 'waiting_choice')" to arrayOf(taskId.toString())
        } else {
            "task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')" to arrayOf(taskId.toString(), occurrenceDate)
        }
        val toCancel = mutableListOf<Triple<Long, String?, String>>()
        db.rawQuery("SELECT id, occurrence_date, title FROM reminders WHERE $sel", args).use { c ->
            while (c.moveToNext()) {
                toCancel.add(Triple(c.getLong(0), if (c.isNull(1)) null else c.getString(1), c.getString(2)))
            }
        }
        for ((rid, occ, title) in toCancel) {
            val cv = ContentValues().apply {
                put("status", AppConstants.REMINDER_STATUS_CANCELLED)
                put("completed_at", stamp)
                put("updated_at", stamp)
            }
            db.update("reminders", cv, "id = ?", arrayOf(rid.toString()))
            logHistory(db, taskId, occ, title, "Cancelled", reason, "app", stamp)
        }
    }

    private fun nextOccurrenceDate(task: TaskRecord, today: LocalDate): String? {
        if (task.repeatMode == AppConstants.REPEAT_ONCE) return task.dueDate
        var d = today
        repeat(14) {
            if (TimeUtil.occursOn(task, d)) return d.toString()
            d = d.plusDays(1)
        }
        return null
    }

    private fun isOccurrenceDoneOrSkipped(db: SQLiteDatabase, taskId: Long, occDate: String): Boolean {
        db.rawQuery(
            "SELECT status FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
            arrayOf(taskId.toString(), occDate),
        ).use { c ->
            return c.moveToFirst() && c.getString(0) in setOf("done", "skipped")
        }
    }

    private fun logHistory(
        db: SQLiteDatabase,
        taskId: Long?,
        occurrenceDate: String?,
        title: String,
        status: String,
        reason: String,
        channel: String,
        firedAt: String,
    ) {
        val cv = ContentValues().apply {
            if (taskId != null) put("task_id", taskId) else putNull("task_id")
            if (occurrenceDate != null) put("occurrence_date", occurrenceDate) else putNull("occurrence_date")
            put("title", title)
            put("status", status)
            put("reason", reason)
            put("channel", channel)
            put("fired_at", firedAt)
        }
        db.insert("reminder_history", null, cv)
    }

    private fun tableToJsonArray(db: SQLiteDatabase, sql: String): JSONArray {
        val arr = JSONArray()
        db.rawQuery(sql, null).use { c ->
            while (c.moveToNext()) {
                val obj = JSONObject()
                for (i in 0 until c.columnCount) {
                    val col = c.getColumnName(i)
                    when (c.getType(i)) {
                        Cursor.FIELD_TYPE_NULL -> obj.put(col, JSONObject.NULL)
                        Cursor.FIELD_TYPE_INTEGER -> obj.put(col, c.getLong(i))
                        Cursor.FIELD_TYPE_FLOAT -> obj.put(col, c.getDouble(i))
                        else -> obj.put(col, c.getString(i))
                    }
                }
                arr.put(obj)
            }
        }
        return arr
    }

    private fun encodeTemplateTasks(tasks: List<TemplateTaskSpec>): String {
        val arr = JSONArray()
        for (t in tasks) {
            arr.put(
                JSONObject()
                    .put("title", t.title)
                    .put("notes", t.notes)
                    .put("start_time", t.startTime ?: JSONObject.NULL)
                    .put("priority", t.priority)
                    .put("important", t.important)
                    .put("task_type", t.taskType)
                    .put("call_person", t.callPerson)
                    .put("call_phone", t.callPhone)
                    .put("reminder_mode", t.reminderMode)
                    .put("custom_minutes", t.customMinutes)
                    .put("warn_10m_before", t.warn10mBefore)
                    .put("notify_at_time", t.notifyAtTime),
            )
        }
        return arr.toString()
    }

    private fun decodeTemplateTasks(json: String): List<TemplateTaskSpec> {
        val list = mutableListOf<TemplateTaskSpec>()
        runCatching {
            val arr = JSONArray(json)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                list.add(
                    TemplateTaskSpec(
                        title = o.optString("title", ""),
                        notes = o.optString("notes", ""),
                        startTime = if (o.isNull("start_time")) null else o.optString("start_time").takeIf { it.isNotBlank() },
                        priority = o.optString("priority", AppConstants.PRIORITY_NORMAL),
                        important = o.optBoolean("important", false),
                        taskType = o.optString("task_type", AppConstants.TYPE_TASK),
                        callPerson = o.optString("call_person", ""),
                        callPhone = o.optString("call_phone", ""),
                        reminderMode = o.optString("reminder_mode", AppConstants.REMINDER_NONE),
                        customMinutes = o.optInt("custom_minutes", 0),
                        warn10mBefore = o.optBoolean("warn_10m_before", false),
                        notifyAtTime = o.optBoolean("notify_at_time", false),
                    )
                )
            }
        }
        return list
    }

    private fun Cursor.toTaskRecord() = TaskRecord(
        id = getLong(getColumnIndexOrThrow("id")),
        title = getString(getColumnIndexOrThrow("title")),
        notes = getString(getColumnIndexOrThrow("notes")),
        dueDate = getString(getColumnIndexOrThrow("due_date")),
        startTime = getColumnIndexOrThrow("start_time").let { if (isNull(it)) null else getString(it) },
        priority = getString(getColumnIndexOrThrow("priority")),
        important = getInt(getColumnIndexOrThrow("important")) == 1,
        taskType = getString(getColumnIndexOrThrow("task_type")),
        callPerson = getString(getColumnIndexOrThrow("call_person")),
        callPhone = getString(getColumnIndexOrThrow("call_phone")),
        repeatMode = getString(getColumnIndexOrThrow("repeat_mode")),
        reminderMode = getString(getColumnIndexOrThrow("reminder_mode")),
        customMinutes = getInt(getColumnIndexOrThrow("custom_minutes")),
        reminderCustomAt = getColumnIndexOrThrow("reminder_custom_at").let { if (isNull(it)) null else getString(it) },
        createdAt = getString(getColumnIndexOrThrow("created_at")),
        updatedAt = getString(getColumnIndexOrThrow("updated_at")),
        seriesId = getColumnIndexOrThrow("series_id").let { if (isNull(it)) null else getString(it) },
        isPaused = getInt(getColumnIndexOrThrow("is_paused")) == 1,
        reminderBehavior = getString(getColumnIndexOrThrow("reminder_behavior")),
        isCompulsory = getInt(getColumnIndexOrThrow("is_compulsory")) == 1,
        warn10mBefore = getInt(getColumnIndexOrThrow("warn_10m_before")) == 1,
        notifyAtTime = getInt(getColumnIndexOrThrow("notify_at_time")) == 1,
    )

    private fun Cursor.toReminderRecord() = ReminderRecord(
        id = getLong(getColumnIndexOrThrow("id")),
        taskId = getColumnIndexOrThrow("task_id").let { if (isNull(it)) null else getLong(it) },
        occurrenceDate = getColumnIndexOrThrow("occurrence_date").let { if (isNull(it)) null else getString(it) },
        title = getString(getColumnIndexOrThrow("title")),
        callPerson = getString(getColumnIndexOrThrow("call_person")),
        callPhone = getString(getColumnIndexOrThrow("call_phone")),
        important = getInt(getColumnIndexOrThrow("important")) == 1,
        behavior = getString(getColumnIndexOrThrow("behavior")),
        status = getString(getColumnIndexOrThrow("status")),
        fireAt = getString(getColumnIndexOrThrow("fire_at")),
        baseFireAt = getString(getColumnIndexOrThrow("base_fire_at")),
        lastFiredAt = getColumnIndexOrThrow("last_fired_at").let { if (isNull(it)) null else getString(it) },
        firedCount = getInt(getColumnIndexOrThrow("fired_count")),
        stepSeq = getInt(getColumnIndexOrThrow("step_seq")),
        completedAt = getColumnIndexOrThrow("completed_at").let { if (isNull(it)) null else getString(it) },
        createdAt = getString(getColumnIndexOrThrow("created_at")),
        updatedAt = getString(getColumnIndexOrThrow("updated_at")),
        category = getString(getColumnIndexOrThrow("category")),
        notes = getString(getColumnIndexOrThrow("notes")),
        itemKind = getString(getColumnIndexOrThrow("item_kind")),
        notifyStage = getString(getColumnIndexOrThrow("notify_stage")),
    )

    companion object {
        private const val DB_NAME = "my-day.db"
        private const val DB_VERSION = 1
    }
}
