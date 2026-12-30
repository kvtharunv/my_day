package com.myday.app

import com.myday.app.domain.AppConstants
import com.myday.app.domain.QuickAddParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class QuickAddParserTest {
    private val fixedNow = ZonedDateTime.of(2026, 12, 30, 10, 0, 0, 0, ZoneId.of("Asia/Kolkata"))

    @Test
    fun parsesCallTaskWithReminderOffset() {
        val res = QuickAddParser.parse("Call Ramesh tomorrow 11 AM remind me 10 min before high", fixedNow)
        assertTrue(res.ok)
        assertEquals("task", res.itemKind)
        assertEquals("2026-12-31", res.dueDate)
        assertEquals("11:00", res.startTime)
        assertEquals(AppConstants.TYPE_CALL, res.taskType)
        assertEquals("Ramesh", res.callPerson)
        assertEquals(AppConstants.PRIORITY_HIGH, res.priority)
        assertEquals(AppConstants.REMINDER_10M, res.reminderMode)
        assertTrue(res.warn10mBefore)
    }

    @Test
    fun parsesStandaloneFlexibleReminder() {
        val res = QuickAddParser.parse("Remind me to pay electricity bill today 5 PM", fixedNow)
        assertTrue(res.ok)
        assertEquals("reminder", res.itemKind)
        assertEquals(AppConstants.REMINDER_CATEGORY_PAYMENT, res.reminderCategory)
        assertEquals("2026-12-30", res.dueDate)
        assertEquals("17:00", res.startTime)
        assertEquals("Pay electricity bill", res.title)
    }

    @Test
    fun parsesRepeatingTask() {
        val res = QuickAddParser.parse("Standup meeting weekdays 9:30 am", fixedNow)
        assertTrue(res.ok)
        assertEquals("task", res.itemKind)
        assertEquals(AppConstants.REPEAT_WEEKDAYS, res.repeatMode)
        assertEquals(AppConstants.TYPE_MEETING, res.taskType)
        assertEquals("09:30", res.startTime)
    }

    @Test
    fun asksClarificationForAmbiguousTime() {
        val res = QuickAddParser.parse("Doctor visit at 5", fixedNow)
        assertFalse(res.ok)
        assertTrue(res.needsClarification)
        assertTrue(res.questions.isNotEmpty())
    }
}
