package com.myday.app.domain

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

object TimeUtil {
    private val DATE_FMT = DateTimeFormatter.ISO_LOCAL_DATE
    private val DATE_HEADER_FMT = DateTimeFormatter.ofPattern("EEEE, dd MMM yyyy", Locale.getDefault())
    private val DATE_SHORT_FMT = DateTimeFormatter.ofPattern("dd MMM", Locale.getDefault())
    private val MONTH_YEAR_FMT = DateTimeFormatter.ofPattern("MMMM yyyy", Locale.getDefault())
    private val TIME_12H_FMT = DateTimeFormatter.ofPattern("h:mm a", Locale.getDefault())
    private val TIME_24H_FMT = DateTimeFormatter.ofPattern("HH:mm", Locale.getDefault())
    private val BACKUP_STAMP_FMT = DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss", Locale.US)

    fun localZone(): ZoneId = ZoneId.systemDefault()

    fun nowLocal(): ZonedDateTime = ZonedDateTime.now(localZone())

    fun todayLocal(): LocalDate = nowLocal().toLocalDate()

    fun todayIso(): String = todayLocal().format(DATE_FMT)

    fun parseDate(value: String): LocalDate = LocalDate.parse(value.trim(), DATE_FMT)

    fun parseTime(value: String?): LocalTime? {
        if (value.isNullOrBlank()) return null
        return runCatching {
            val parts = value.trim().split(":")
            if (parts.size != 2) return null
            LocalTime.of(parts[0].toInt(), parts[1].toInt())
        }.getOrNull()
    }

    fun combineLocal(date: LocalDate, time: LocalTime): ZonedDateTime =
        ZonedDateTime.of(date, time, localZone())

    fun combineLocal(dateStr: String, timeStr: String?): ZonedDateTime {
        val d = parseDate(dateStr)
        val t = parseTime(timeStr) ?: LocalTime.of(0, 0)
        return combineLocal(d, t)
    }

    fun parseIsoLocal(value: String?): ZonedDateTime? {
        if (value.isNullOrBlank()) return null
        val raw = value.trim()
        return runCatching {
            OffsetDateTime.parse(raw).atZoneSameInstant(localZone())
        }.recoverCatching {
            LocalDateTime.parse(raw.replace(' ', 'T')).atZone(localZone())
        }.getOrNull()
    }

    fun formatIsoLocal(dt: ZonedDateTime): String =
        dt.withZoneSameInstant(localZone()).withNano(0).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)

    fun formatTime12h(hhmm: String?): String {
        val t = parseTime(hhmm) ?: return "Anytime"
        return t.format(TIME_12H_FMT)
    }

    fun formatTime24h(time: LocalTime): String = time.format(TIME_24H_FMT)

    fun formatDateHeader(dateStr: String): String =
        runCatching { parseDate(dateStr).format(DATE_HEADER_FMT) }.getOrDefault(dateStr)

    fun formatDateHeader(date: LocalDate): String = date.format(DATE_HEADER_FMT)

    fun formatDateShort(dateStr: String): String =
        runCatching { parseDate(dateStr).format(DATE_SHORT_FMT) }.getOrDefault(dateStr)

    fun formatMonthYear(date: LocalDate): String = date.format(MONTH_YEAR_FMT)

    fun backupStamp(now: ZonedDateTime = nowLocal()): String = now.format(BACKUP_STAMP_FMT)

    fun formatFireAtShort(iso: String): String {
        val dt = parseIsoLocal(iso) ?: return iso
        val date = dt.toLocalDate()
        val today = todayLocal()
        val dayPrefix = when (date) {
            today -> "Today"
            today.plusDays(1) -> "Tomorrow"
            today.minusDays(1) -> "Yesterday"
            else -> date.format(DATE_SHORT_FMT)
        }
        return "$dayPrefix · ${dt.toLocalTime().format(TIME_12H_FMT)}"
    }

    fun occursOn(task: TaskRecord, day: LocalDate): Boolean {
        if (task.isPaused) return false
        val start = runCatching { parseDate(task.dueDate) }.getOrNull() ?: return false
        if (day.isBefore(start)) return false
        return when (task.repeatMode) {
            AppConstants.REPEAT_ONCE -> day == start
            AppConstants.REPEAT_DAILY -> true
            AppConstants.REPEAT_WEEKDAYS ->
                day.dayOfWeek != DayOfWeek.SATURDAY && day.dayOfWeek != DayOfWeek.SUNDAY
            AppConstants.REPEAT_WEEKLY -> day.dayOfWeek == start.dayOfWeek
            else -> day == start
        }
    }

    fun computeReminderFireAt(
        occurrenceDate: String,
        startTime: String?,
        reminderMode: String,
        customMinutes: Int = 0,
        customAt: String? = null,
    ): ZonedDateTime? {
        if (reminderMode.isBlank() || reminderMode == AppConstants.REMINDER_NONE) return null
        val occ = runCatching { parseDate(occurrenceDate) }.getOrNull() ?: return null

        if (reminderMode == AppConstants.REMINDER_CUSTOM && !customAt.isNullOrBlank()) {
            val parsedCustom = parseIsoLocal(customAt)
            if (parsedCustom != null) {
                if (parsedCustom.toLocalDate() == occ) return parsedCustom
                if (startTime.isNullOrBlank()) {
                    return ZonedDateTime.of(
                        occ,
                        parsedCustom.toLocalTime().withSecond(0).withNano(0),
                        localZone(),
                    )
                }
                return parsedCustom
            }
        }

        val baseTime = parseTime(startTime) ?: LocalTime.of(9, 0)
        val baseDt = combineLocal(occ, baseTime)
        return when (reminderMode) {
            AppConstants.REMINDER_AT_START -> baseDt
            AppConstants.REMINDER_10M -> baseDt.minusMinutes(10)
            AppConstants.REMINDER_1H -> baseDt.minusHours(1)
            AppConstants.REMINDER_1D -> baseDt.minusDays(1)
            AppConstants.REMINDER_CUSTOM -> baseDt.minusMinutes(customMinutes.coerceAtLeast(0).toLong())
            else -> null
        }
    }

    fun sanitizeTel(phone: String): String =
        phone.filter { it.isDigit() || it == '+' }

    fun normalizeHhmm(input: String?, fallback: String): String {
        val t = parseTime(input) ?: return fallback
        return t.format(TIME_24H_FMT)
    }
}
