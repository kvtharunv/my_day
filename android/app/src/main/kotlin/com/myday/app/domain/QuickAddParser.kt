package com.myday.app.domain

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.Month
import java.time.ZonedDateTime
import java.util.Locale

object QuickAddParser {
    private val WEEKDAY_MAP = mapOf(
        "mon" to DayOfWeek.MONDAY,
        "monday" to DayOfWeek.MONDAY,
        "tue" to DayOfWeek.TUESDAY,
        "tues" to DayOfWeek.TUESDAY,
        "tuesday" to DayOfWeek.TUESDAY,
        "wed" to DayOfWeek.WEDNESDAY,
        "wednesday" to DayOfWeek.WEDNESDAY,
        "thu" to DayOfWeek.THURSDAY,
        "thur" to DayOfWeek.THURSDAY,
        "thurs" to DayOfWeek.THURSDAY,
        "thursday" to DayOfWeek.THURSDAY,
        "fri" to DayOfWeek.FRIDAY,
        "friday" to DayOfWeek.FRIDAY,
        "sat" to DayOfWeek.SATURDAY,
        "saturday" to DayOfWeek.SATURDAY,
        "sun" to DayOfWeek.SUNDAY,
        "sunday" to DayOfWeek.SUNDAY,
    )

    private val MONTH_MAP = mapOf(
        "jan" to Month.JANUARY, "january" to Month.JANUARY,
        "feb" to Month.FEBRUARY, "february" to Month.FEBRUARY,
        "mar" to Month.MARCH, "march" to Month.MARCH,
        "apr" to Month.APRIL, "april" to Month.APRIL,
        "may" to Month.MAY,
        "jun" to Month.JUNE, "june" to Month.JUNE,
        "jul" to Month.JULY, "july" to Month.JULY,
        "aug" to Month.AUGUST, "august" to Month.AUGUST,
        "sep" to Month.SEPTEMBER, "sept" to Month.SEPTEMBER, "september" to Month.SEPTEMBER,
        "oct" to Month.OCTOBER, "october" to Month.OCTOBER,
        "nov" to Month.NOVEMBER, "november" to Month.NOVEMBER,
        "dec" to Month.DECEMBER, "december" to Month.DECEMBER,
    )

    private fun removeSpan(text: String, range: IntRange): String {
        val left = text.substring(0, range.first)
        val right = text.substring((range.last + 1).coerceAtMost(text.length))
        return if (left.isNotEmpty() && !left.endsWith(" ") && right.isNotEmpty() && !right.startsWith(" ")) {
            "$left $right"
        } else {
            left + right
        }
    }

    private fun extractCallPerson(title: String): String {
        val m = Regex("(?i)^call\\s+(.+)$").find(title.trim()) ?: return ""
        val rest = m.groupValues[1]
            .split(Regex("(?i)\\s+(?:about|regarding|re:|for)\\s+"), limit = 2)
            .first()
            .trim()
        return rest.split(Regex("\\s+")).filter { it.isNotBlank() }.take(3).joinToString(" ")
    }

    private fun detectReminderCategory(title: String): String = when {
        Regex("(?i)\\bcall\\b").containsMatchIn(title) -> AppConstants.REMINDER_CATEGORY_CALL
        Regex("(?i)\\b(?:meeting|meet)\\b").containsMatchIn(title) -> AppConstants.REMINDER_CATEGORY_MEETING
        Regex("(?i)\\b(?:pay|bill|rent|electricity|water|tax|emi|invoice|fee|recharge)\\b").containsMatchIn(title) ->
            AppConstants.REMINDER_CATEGORY_PAYMENT
        Regex("(?i)\\b(?:doctor|dentist|grocer|family|birthday|personal|home|mom|dad)\\b").containsMatchIn(title) ->
            AppConstants.REMINDER_CATEGORY_PERSONAL
        else -> AppConstants.REMINDER_CATEGORY_WORK
    }

    fun parse(rawText: String, now: ZonedDateTime = TimeUtil.nowLocal()): QuickAddParseResult {
        val today = now.toLocalDate()
        var working = rawText.trim()
        val questions = mutableListOf<String>()
        val warnings = mutableListOf<String>()

        if (working.isEmpty() || !Regex("[A-Za-z0-9]").containsMatchIn(working)) {
            return QuickAddParseResult(
                rawText = rawText,
                ok = false,
                needsClarification = true,
                title = "",
                dueDate = today.toString(),
                startTime = null,
                priority = AppConstants.PRIORITY_NORMAL,
                important = false,
                taskType = AppConstants.TYPE_TASK,
                callPerson = "",
                repeatMode = AppConstants.REPEAT_ONCE,
                reminderMode = AppConstants.REMINDER_NONE,
                customMinutes = 0,
                explicitDate = false,
                questions = listOf("Enter something like 'Remind me to pay rent today 5 PM' or 'Call Ramesh tomorrow 11 AM'."),
            )
        }

        // 1. Reminder offset or standalone reminder intent
        var reminderMode = AppConstants.REMINDER_NONE
        var customMinutes = 0
        var reminderRequested = false
        var itemKind = "task"
        var kindUncertain = false
        var warn10mBefore = false
        var strippedPrefix = false

        val offsetPatterns = listOf(
            Regex("(?i)\\bremind(?:\\s+me)?\\s+(?:at\\s+start|on\\s+time)\\b") to "at_start",
            Regex("(?i)\\bremind(?:\\s+me)?\\s+(\\d+)\\s*(?:min(?:ute)?s?|m)\\s+before\\b") to "minutes",
            Regex("(?i)\\bremind(?:\\s+me)?\\s+(\\d+)\\s*(?:hours?|hrs?|h)\\s+before\\b") to "hours",
            Regex("(?i)\\bremind(?:\\s+me)?\\s+(\\d+)\\s*(?:days?|d)\\s+before\\b") to "days",
        )
        var matchedOffset = false
        for ((regex, unit) in offsetPatterns) {
            val m = regex.find(working) ?: continue
            matchedOffset = true
            reminderRequested = true
            if (unit == "at_start") {
                reminderMode = AppConstants.REMINDER_AT_START
            } else {
                val qty = m.groupValues[1].toIntOrNull() ?: 0
                if (qty <= 0) {
                    questions.add("Reminder offset must be greater than 0.")
                } else {
                    when (unit) {
                        "minutes" -> when (qty) {
                            10 -> {
                                reminderMode = AppConstants.REMINDER_10M
                                warn10mBefore = true
                            }
                            60 -> reminderMode = AppConstants.REMINDER_1H
                            1440 -> reminderMode = AppConstants.REMINDER_1D
                            else -> {
                                reminderMode = AppConstants.REMINDER_CUSTOM
                                customMinutes = qty
                            }
                        }
                        "hours" -> when (qty) {
                            1 -> reminderMode = AppConstants.REMINDER_1H
                            24 -> reminderMode = AppConstants.REMINDER_1D
                            else -> {
                                reminderMode = AppConstants.REMINDER_CUSTOM
                                customMinutes = qty * 60
                            }
                        }
                        "days" -> when (qty) {
                            1 -> reminderMode = AppConstants.REMINDER_1D
                            else -> {
                                reminderMode = AppConstants.REMINDER_CUSTOM
                                customMinutes = qty * 1440
                            }
                        }
                    }
                }
            }
            working = removeSpan(working, m.range)
            break
        }

        if (!matchedOffset) {
            val leadReminder = Regex("(?i)^remind(?:\\s+me)?(?:\\s+to|\\s+about|\\s*:)?\\s+").find(working)
            if (leadReminder != null) {
                itemKind = "reminder"
                reminderRequested = true
                reminderMode = AppConstants.REMINDER_AT_START
                strippedPrefix = true
                working = removeSpan(working, leadReminder.range)
            } else {
                val trailReminder = Regex("(?i)\\breminder\\b").find(working)
                if (trailReminder != null) {
                    itemKind = "reminder"
                    reminderRequested = true
                    reminderMode = AppConstants.REMINDER_AT_START
                    working = removeSpan(working, trailReminder.range)
                }
            }
        }

        // 2. Priority & Important
        var priority = AppConstants.PRIORITY_NORMAL
        var important = false
        val impRegex = Regex("(?i)\\b(?:important|urgent|critical|asap|must)\\b|!{2,}")
        impRegex.find(working)?.let {
            important = true
            priority = AppConstants.PRIORITY_HIGH
            working = removeSpan(working, it.range)
        }
        Regex("(?i)\\b(?:high\\s+priority|priority\\s*[:=]?\\s*high|\\bhigh\\b)").find(working)?.let {
            priority = AppConstants.PRIORITY_HIGH
            working = removeSpan(working, it.range)
        }
        Regex("(?i)\\b(?:low\\s+priority|priority\\s*[:=]?\\s*low)\\b").find(working)?.let {
            if (!important) priority = AppConstants.PRIORITY_LOW
            working = removeSpan(working, it.range)
        }

        // 3. Repeat mode
        var repeatMode = AppConstants.REPEAT_ONCE
        val repeatPatterns = listOf(
            Regex("(?i)\\b(?:every\\s+weekday|weekdays?|mon\\s*-\\s*fri)\\b") to AppConstants.REPEAT_WEEKDAYS,
            Regex("(?i)\\b(?:every\\s+day|daily)\\b") to AppConstants.REPEAT_DAILY,
            Regex("(?i)\\b(?:every\\s+week|weekly)\\b") to AppConstants.REPEAT_WEEKLY,
        )
        for ((regex, mode) in repeatPatterns) {
            val m = regex.find(working) ?: continue
            repeatMode = mode
            working = removeSpan(working, m.range)
            break
        }

        // 4. Date parsing
        var dueDate: LocalDate = today
        var explicitDate = false

        val isoDateRegex = Regex("\\b(\\d{4}-\\d{2}-\\d{2})\\b")
        isoDateRegex.find(working)?.let { m ->
            runCatching { LocalDate.parse(m.groupValues[1]) }.getOrNull()?.let { parsed ->
                dueDate = parsed
                explicitDate = true
                working = removeSpan(working, m.range)
            }
        }

        if (!explicitDate) {
            Regex("(?i)\\b(?:day\\s+after\\s+tomorrow|overmorrow)\\b").find(working)?.let { m ->
                dueDate = today.plusDays(2)
                explicitDate = true
                working = removeSpan(working, m.range)
            }
        }
        if (!explicitDate) {
            Regex("(?i)\\btomorrow|tmrw\\b").find(working)?.let { m ->
                dueDate = today.plusDays(1)
                explicitDate = true
                working = removeSpan(working, m.range)
            }
        }
        if (!explicitDate) {
            Regex("(?i)\\btoday\\b").find(working)?.let { m ->
                dueDate = today
                explicitDate = true
                working = removeSpan(working, m.range)
            }
        }
        if (!explicitDate) {
            val monthNames = MONTH_MAP.keys.joinToString("|")
            val dayMonthRegex = Regex("(?i)\\b(?:on\\s+)?(\\d{1,2})\\s+($monthNames)(?:\\s+(\\d{4}))?\\b")
            dayMonthRegex.find(working)?.let { m ->
                val day = m.groupValues[1].toIntOrNull() ?: 1
                val month = MONTH_MAP[m.groupValues[2].lowercase(Locale.US)] ?: Month.JANUARY
                val year = m.groupValues[3].toIntOrNull() ?: today.year
                runCatching {
                    var candidate = LocalDate.of(year, month, day)
                    if (m.groupValues[3].isBlank() && candidate.isBefore(today)) {
                        candidate = candidate.plusYears(1)
                    }
                    dueDate = candidate
                    explicitDate = true
                    working = removeSpan(working, m.range)
                }
            }
        }
        if (!explicitDate) {
            val monthNames = MONTH_MAP.keys.joinToString("|")
            val monthDayRegex = Regex("(?i)\\b(?:on\\s+)?($monthNames)\\s+(\\d{1,2})(?:,?\\s+(\\d{4}))?\\b")
            monthDayRegex.find(working)?.let { m ->
                val month = MONTH_MAP[m.groupValues[1].lowercase(Locale.US)] ?: Month.JANUARY
                val day = m.groupValues[2].toIntOrNull() ?: 1
                val year = m.groupValues[3].toIntOrNull() ?: today.year
                runCatching {
                    var candidate = LocalDate.of(year, month, day)
                    if (m.groupValues[3].isBlank() && candidate.isBefore(today)) {
                        candidate = candidate.plusYears(1)
                    }
                    dueDate = candidate
                    explicitDate = true
                    working = removeSpan(working, m.range)
                }
            }
        }
        if (!explicitDate) {
            val dayNames = WEEKDAY_MAP.keys.joinToString("|")
            val weekdayRegex = Regex("(?i)\\b(?:(next|this|on)\\s+)?($dayNames)\\b")
            weekdayRegex.find(working)?.let { m ->
                val mod = m.groupValues[1].lowercase(Locale.US)
                val targetDow = WEEKDAY_MAP[m.groupValues[2].lowercase(Locale.US)]
                if (targetDow != null) {
                    var delta = (targetDow.value - today.dayOfWeek.value + 7) % 7
                    if (mod == "next" && delta == 0) delta = 7
                    if (mod == "next" && delta < 7) {
                        // keep upcoming occurrence
                    } else if (mod.isBlank() && delta == 0) {
                        delta = 0
                    }
                    dueDate = today.plusDays(delta.toLong())
                    explicitDate = true
                    working = removeSpan(working, m.range)
                }
            }
        }

        // 5. Time parsing
        val parsedTimes = mutableListOf<String>()

        val amPmRegex = Regex("(?i)\\b(?:at\\s+|@\\s*)?(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm)\\b")
        amPmRegex.findAll(working).toList().asReversed().forEach { m ->
            val hrRaw = m.groupValues[1].toIntOrNull() ?: -1
            val min = m.groupValues[2].toIntOrNull() ?: 0
            val mer = m.groupValues[3].lowercase(Locale.US)
            if (hrRaw !in 1..12 || min !in 0..59) {
                questions.add("Invalid time '${m.value.trim()}'.")
            } else {
                val hr24 = when {
                    mer == "am" && hrRaw == 12 -> 0
                    mer == "pm" && hrRaw != 12 -> hrRaw + 12
                    else -> hrRaw
                }
                parsedTimes.add(0, String.format(Locale.US, "%02d:%02d", hr24, min))
            }
            working = removeSpan(working, m.range)
        }

        val h24Regex = Regex("(?i)\\b(?:at\\s+|@\\s*)?(\\d{1,2}):(\\d{2})\\b")
        h24Regex.findAll(working).toList().asReversed().forEach { m ->
            val hr = m.groupValues[1].toIntOrNull() ?: -1
            val min = m.groupValues[2].toIntOrNull() ?: -1
            if (hr !in 0..23 || min !in 0..59) {
                questions.add("Invalid 24-hour time '${m.value.trim()}'.")
            } else {
                parsedTimes.add(0, String.format(Locale.US, "%02d:%02d", hr, min))
            }
            working = removeSpan(working, m.range)
        }

        val ambigAt = Regex("(?i)(?:\\bat\\s+|@\\s*)(\\d{1,2})\\b(?!\\s*(?:am|pm|:|\\d))")
        ambigAt.findAll(working).toList().asReversed().forEach { m ->
            val num = m.groupValues[1].toIntOrNull() ?: -1
            if (num in 0..23) {
                questions.add("Time '${m.value.trim()}' is ambiguous — please specify AM/PM or HH:MM.")
                working = removeSpan(working, m.range)
            }
        }

        val startTime = when {
            parsedTimes.distinct().size > 1 -> {
                questions.add("Multiple times found (${parsedTimes.joinToString(", ")}) — pick the right one.")
                parsedTimes.first()
            }
            parsedTimes.isNotEmpty() -> parsedTimes.first()
            else -> null
        }

        if (reminderRequested && reminderMode != AppConstants.REMINDER_NONE && startTime == null && itemKind == "task") {
            questions.add("Add a start time for the reminder offset (e.g. '11 AM' or '14:30').")
        }
        if (itemKind == "reminder" && startTime == null) {
            questions.add("A reminder needs a scheduled time (e.g. '4 PM' or '16:00').")
        }
        if (itemKind == "reminder" && repeatMode != AppConstants.REPEAT_ONCE) {
            kindUncertain = true
            questions.add("Repeating items are Daily Tasks, while Reminders are flexible one-off alerts.")
        }

        // 6. Clean title & infer type/category
        var cleaned = working
            .replace(Regex("\\s+"), " ")
            .trim(' ', ',', ';', '-')
            .replace(Regex("(?i)\\s+(?:at|on|@)$"), "")
            .trim(' ', ',', ';', '-')

        if (strippedPrefix && cleaned.isNotEmpty() && cleaned[0].isLowerCase()) {
            cleaned = cleaned[0].uppercaseChar() + cleaned.substring(1)
        }

        if (cleaned.isEmpty()) {
            questions.add("What is the title? Only date/time modifiers were found.")
        }

        var taskType = AppConstants.TYPE_TASK
        var callPerson = ""
        when {
            Regex("(?i)\\bcall\\b").containsMatchIn(cleaned) -> {
                taskType = AppConstants.TYPE_CALL
                callPerson = extractCallPerson(cleaned)
            }
            Regex("(?i)\\bmeeting\\b").containsMatchIn(cleaned) -> taskType = AppConstants.TYPE_MEETING
            Regex("(?i)\\broutine\\b").containsMatchIn(cleaned) -> taskType = AppConstants.TYPE_ROUTINE
        }

        val reminderCategory = if (itemKind == "reminder") {
            detectReminderCategory(cleaned)
        } else if (taskType == AppConstants.TYPE_CALL) {
            AppConstants.REMINDER_CATEGORY_CALL
        } else {
            AppConstants.REMINDER_CATEGORY_WORK
        }

        val previewReminderTime = if (reminderMode != AppConstants.REMINDER_NONE && startTime != null) {
            TimeUtil.computeReminderFireAt(dueDate.toString(), startTime, reminderMode, customMinutes)?.let { dt ->
                "${TimeUtil.formatTime24h(dt.toLocalTime())} (${TimeUtil.formatTime12h(TimeUtil.formatTime24h(dt.toLocalTime()))})"
            }
        } else {
            null
        }

        val needsClarification = questions.isNotEmpty()
        return QuickAddParseResult(
            rawText = rawText,
            ok = !needsClarification,
            needsClarification = needsClarification,
            title = cleaned,
            dueDate = dueDate.toString(),
            startTime = startTime,
            priority = priority,
            important = important,
            taskType = taskType,
            callPerson = callPerson,
            repeatMode = repeatMode,
            reminderMode = reminderMode,
            customMinutes = customMinutes,
            explicitDate = explicitDate,
            itemKind = itemKind,
            kindUncertain = kindUncertain,
            reminderCategory = reminderCategory,
            warn10mBefore = warn10mBefore,
            previewReminderTime = previewReminderTime,
            questions = questions,
            warnings = warnings,
        )
    }
}
