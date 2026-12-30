package com.myday.app

import com.myday.app.domain.AppConstants
import com.myday.app.domain.TaskRecord
import com.myday.app.domain.TimeUtil
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

class TimeUtilTest {
    private fun task(due: String, repeat: String, paused: Boolean = false) = TaskRecord(
        id = 1,
        title = "Test",
        notes = "",
        dueDate = due,
        startTime = "09:00",
        priority = AppConstants.PRIORITY_NORMAL,
        important = false,
        taskType = AppConstants.TYPE_TASK,
        callPerson = "",
        callPhone = "",
        repeatMode = repeat,
        reminderMode = AppConstants.REMINDER_NONE,
        customMinutes = 0,
        reminderCustomAt = null,
        createdAt = "",
        updatedAt = "",
        isPaused = paused,
    )

    @Test
    fun weekdayTaskSkipsWeekend() {
        val t = task("2026-12-28", AppConstants.REPEAT_WEEKDAYS) // Mon
        assertTrue(TimeUtil.occursOn(t, LocalDate.of(2026, 12, 30))) // Wed
        assertFalse(TimeUtil.occursOn(t, LocalDate.of(2027, 1, 2))) // Sat
        assertFalse(TimeUtil.occursOn(t, LocalDate.of(2027, 1, 3))) // Sun
    }

    @Test
    fun pausedTaskDoesNotOccur() {
        val t = task("2026-12-28", AppConstants.REPEAT_DAILY, paused = true)
        assertFalse(TimeUtil.occursOn(t, LocalDate.of(2026, 12, 30)))
    }

    @Test
    fun weeklyTaskMatchesStartWeekday() {
        val t = task("2026-12-30", AppConstants.REPEAT_WEEKLY) // Wed
        assertTrue(TimeUtil.occursOn(t, LocalDate.of(2027, 1, 6))) // Wed
        assertFalse(TimeUtil.occursOn(t, LocalDate.of(2027, 1, 7))) // Thu
    }
}
