package com.myday.app.ui.components

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.AppSettings
import com.myday.app.domain.QuickAddParseResult
import com.myday.app.domain.ReminderDraft
import com.myday.app.domain.TaskDraft
import com.myday.app.domain.TemplateRecord
import com.myday.app.domain.TemplateTaskSpec
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.theme.MyDayColors
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZonedDateTime
import java.util.Locale

@Composable
fun PickerChipButton(
    label: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    OutlinedButton(
        onClick = onClick,
        modifier = modifier,
        shape = RoundedCornerShape(10.dp),
    ) {
        Icon(icon, null, modifier = Modifier.padding(end = 6.dp))
        Text(label, maxLines = 1, fontSize = 12.sp)
    }
}

private fun showDatePicker(context: android.content.Context, initial: LocalDate, onPicked: (LocalDate) -> Unit) {
    DatePickerDialog(
        context,
        { _, y, m, d -> onPicked(LocalDate.of(y, m + 1, d)) },
        initial.year,
        initial.monthValue - 1,
        initial.dayOfMonth,
    ).show()
}

private fun showTimePicker(context: android.content.Context, initial: LocalTime, onPicked: (LocalTime) -> Unit) {
    TimePickerDialog(
        context,
        { _, h, min -> onPicked(LocalTime.of(h, min)) },
        initial.hour,
        initial.minute,
        false,
    ).show()
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TaskEditorDialog(
    initial: TaskDraft,
    onDismiss: () -> Unit,
    onSave: (TaskDraft) -> Unit,
) {
    val context = LocalContext.current
    val palette = MyDayColors.current

    var title by remember { mutableStateOf(initial.title) }
    var notes by remember { mutableStateOf(initial.notes) }
    var dueDate by remember { mutableStateOf(runCatching { TimeUtil.parseDate(initial.dueDate) }.getOrDefault(TimeUtil.todayLocal())) }
    var startTime by remember { mutableStateOf(initial.startTime) }
    var priority by remember { mutableStateOf(initial.priority) }
    var important by remember { mutableStateOf(initial.important) }
    var taskType by remember { mutableStateOf(initial.taskType) }
    var callPerson by remember { mutableStateOf(initial.callPerson) }
    var callPhone by remember { mutableStateOf(initial.callPhone) }
    var repeatMode by remember { mutableStateOf(initial.repeatMode) }
    var reminderMode by remember { mutableStateOf(initial.reminderMode) }
    var warn10m by remember { mutableStateOf(initial.warn10mBefore) }
    var notifyAtTime by remember { mutableStateOf(initial.notifyAtTime) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial.id == null) "New Task (Compulsory)" else "Edit Task") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    label = { Text("Title") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Notes (optional)") },
                    maxLines = 3,
                    modifier = Modifier.fillMaxWidth(),
                )

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PickerChipButton(
                        label = TimeUtil.formatDateShort(dueDate.toString()),
                        icon = Icons.Outlined.CalendarToday,
                        onClick = { showDatePicker(context, dueDate) { dueDate = it } },
                        modifier = Modifier.weight(1f),
                    )
                    PickerChipButton(
                        label = if (startTime != null) TimeUtil.formatTime12h(startTime) else "Anytime",
                        icon = Icons.Outlined.Schedule,
                        onClick = {
                            val initT = TimeUtil.parseTime(startTime) ?: LocalTime.of(9, 0)
                            showTimePicker(context, initT) { startTime = TimeUtil.formatTime24h(it) }
                        },
                        modifier = Modifier.weight(1f),
                    )
                }
                if (startTime != null) {
                    TextButton(onClick = { startTime = null }) {
                        Text("Clear time (Anytime)", fontSize = 12.sp)
                    }
                }

                Text("Priority", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.PRIORITIES.forEach { p ->
                        FilterChip(
                            selected = priority == p,
                            onClick = { priority = p },
                            label = { Text(AppConstants.priorityLabel(p)) },
                        )
                    }
                    FilterChip(
                        selected = important,
                        onClick = { important = !important },
                        label = { Text("★ Important") },
                    )
                }

                Text("Type", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.TASK_TYPES.forEach { t ->
                        FilterChip(
                            selected = taskType == t,
                            onClick = { taskType = t },
                            label = { Text(t) },
                        )
                    }
                }

                if (taskType == AppConstants.TYPE_CALL) {
                    OutlinedTextField(
                        value = callPerson,
                        onValueChange = { callPerson = it },
                        label = { Text("Person to call") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = callPhone,
                        onValueChange = { callPhone = it },
                        label = { Text("Phone number") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                Text("Repeat", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.REPEAT_MODES.forEach { mode ->
                        FilterChip(
                            selected = repeatMode == mode,
                            onClick = { repeatMode = mode },
                            label = { Text(AppConstants.repeatLabel(mode)) },
                        )
                    }
                }

                Text("Notification", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(
                        AppConstants.REMINDER_NONE,
                        AppConstants.REMINDER_AT_START,
                        AppConstants.REMINDER_10M,
                        AppConstants.REMINDER_1H,
                        AppConstants.REMINDER_1D,
                    ).forEach { rm ->
                        FilterChip(
                            selected = reminderMode == rm,
                            onClick = { reminderMode = rm },
                            label = { Text(AppConstants.reminderModeLabel(rm)) },
                        )
                    }
                }

                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = warn10m, onCheckedChange = { warn10m = it })
                    Text("10-minute warning popup", style = MaterialTheme.typography.bodySmall)
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = notifyAtTime, onCheckedChange = { notifyAtTime = it })
                    Text("Notify at task start time", style = MaterialTheme.typography.bodySmall)
                }
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    onSave(
                        initial.copy(
                            title = title.trim(),
                            notes = notes.trim(),
                            dueDate = dueDate.toString(),
                            startTime = startTime,
                            priority = priority,
                            important = important,
                            taskType = taskType,
                            callPerson = callPerson.trim(),
                            callPhone = callPhone.trim(),
                            repeatMode = repeatMode,
                            reminderMode = reminderMode,
                            warn10mBefore = warn10m,
                            notifyAtTime = notifyAtTime,
                        )
                    )
                },
                enabled = title.trim().isNotEmpty(),
            ) { Text("Save Task") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReminderEditorDialog(
    initial: ReminderDraft,
    onDismiss: () -> Unit,
    onSave: (ReminderDraft) -> Unit,
) {
    val context = LocalContext.current
    val palette = MyDayColors.current

    var title by remember { mutableStateOf(initial.title) }
    var category by remember { mutableStateOf(initial.category) }
    var notes by remember { mutableStateOf(initial.notes) }
    var callPerson by remember { mutableStateOf(initial.callPerson) }
    var callPhone by remember { mutableStateOf(initial.callPhone) }
    var behavior by remember { mutableStateOf(initial.behavior) }
    var date by remember { mutableStateOf(runCatching { TimeUtil.parseDate(initial.date) }.getOrDefault(TimeUtil.todayLocal())) }
    var time by remember { mutableStateOf(TimeUtil.parseTime(initial.time) ?: LocalTime.of(9, 0)) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial.id == null) "New Reminder (Flexible)" else "Edit Reminder") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    label = { Text("Reminder title") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PickerChipButton(
                        label = TimeUtil.formatDateShort(date.toString()),
                        icon = Icons.Outlined.CalendarToday,
                        onClick = { showDatePicker(context, date) { date = it } },
                        modifier = Modifier.weight(1f),
                    )
                    PickerChipButton(
                        label = TimeUtil.formatTime12h(TimeUtil.formatTime24h(time)),
                        icon = Icons.Outlined.Schedule,
                        onClick = { showTimePicker(context, time) { time = it } },
                        modifier = Modifier.weight(1f),
                    )
                }

                Text("Category", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.REMINDER_CATEGORIES.forEach { cat ->
                        FilterChip(
                            selected = category == cat,
                            onClick = { category = cat },
                            label = { Text(cat) },
                        )
                    }
                }

                if (category == AppConstants.REMINDER_CATEGORY_CALL) {
                    OutlinedTextField(
                        value = callPerson,
                        onValueChange = { callPerson = it },
                        label = { Text("Person to call") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = callPhone,
                        onValueChange = { callPhone = it },
                        label = { Text("Phone number") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                Text("After popup fires", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.REMINDER_BEHAVIORS.forEach { b ->
                        FilterChip(
                            selected = behavior == b,
                            onClick = { behavior = b },
                            label = { Text(AppConstants.reminderBehaviorLabel(b)) },
                        )
                    }
                }

                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Notes (optional)") },
                    maxLines = 3,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    onSave(
                        initial.copy(
                            title = title.trim(),
                            category = category,
                            notes = notes.trim(),
                            callPerson = callPerson.trim(),
                            callPhone = callPhone.trim(),
                            behavior = behavior,
                            date = date.toString(),
                            time = TimeUtil.formatTime24h(time),
                        )
                    )
                },
                enabled = title.trim().isNotEmpty(),
                colors = ButtonDefaults.buttonColors(containerColor = palette.reminder),
            ) { Text("Save Reminder") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun QuickAddPreviewDialog(
    parsed: QuickAddParseResult,
    onDismiss: () -> Unit,
    onSaveTask: (TaskDraft) -> Unit,
    onSaveReminder: (ReminderDraft) -> Unit,
) {
    val palette = MyDayColors.current
    val context = LocalContext.current

    var itemKind by remember { mutableStateOf(parsed.itemKind) }
    var title by remember { mutableStateOf(parsed.title) }
    var date by remember { mutableStateOf(runCatching { TimeUtil.parseDate(parsed.dueDate) }.getOrDefault(TimeUtil.todayLocal())) }
    var timeStr by remember { mutableStateOf(parsed.startTime) }
    var reminderBehavior by remember { mutableStateOf(AppConstants.REMINDER_BEHAVIOR_ONE_TIME) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Confirm Quick Add") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    "\"${parsed.rawText}\"",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                )

                if (parsed.questions.isNotEmpty()) {
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = palette.warningSoft,
                        border = BorderStroke(1.dp, palette.warning.copy(alpha = 0.4f)),
                    ) {
                        Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            parsed.questions.forEach { q ->
                                Text("• $q", style = MaterialTheme.typography.bodySmall, color = palette.warning)
                            }
                        }
                    }
                }

                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(
                        selected = itemKind == "task",
                        onClick = { itemKind = "task" },
                        label = { Text("Task (Compulsory)") },
                    )
                    FilterChip(
                        selected = itemKind == "reminder",
                        onClick = { itemKind = "reminder" },
                        label = { Text("Reminder (Flexible)") },
                    )
                }

                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    label = { Text("Title") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PickerChipButton(
                        label = TimeUtil.formatDateShort(date.toString()),
                        icon = Icons.Outlined.CalendarToday,
                        onClick = { showDatePicker(context, date) { date = it } },
                        modifier = Modifier.weight(1f),
                    )
                    PickerChipButton(
                        label = if (timeStr != null) TimeUtil.formatTime12h(timeStr) else "Set time",
                        icon = Icons.Outlined.Schedule,
                        onClick = {
                            val initT = TimeUtil.parseTime(timeStr) ?: LocalTime.of(9, 0)
                            showTimePicker(context, initT) { timeStr = TimeUtil.formatTime24h(it) }
                        },
                        modifier = Modifier.weight(1f),
                    )
                }

                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    StatusBadge("Priority: ${AppConstants.priorityLabel(parsed.priority)}", palette.accentSoft, palette.accent)
                    if (parsed.repeatMode != AppConstants.REPEAT_ONCE) {
                        StatusBadge(AppConstants.repeatLabel(parsed.repeatMode), palette.violetSoft, palette.violet)
                    }
                    if (itemKind == "reminder") {
                        StatusBadge(parsed.reminderCategory, palette.reminderSoft, palette.reminder)
                    } else if (parsed.reminderMode != AppConstants.REMINDER_NONE) {
                        StatusBadge(AppConstants.reminderModeLabel(parsed.reminderMode, parsed.customMinutes), palette.reminderSoft, palette.reminder)
                    }
                }

                if (itemKind == "reminder") {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        AppConstants.REMINDER_BEHAVIORS.forEach { b ->
                            FilterChip(
                                selected = reminderBehavior == b,
                                onClick = { reminderBehavior = b },
                                label = { Text(AppConstants.reminderBehaviorLabel(b)) },
                            )
                        }
                    }
                }
            }
        },
        confirmButton = {
            val canSave = title.trim().isNotEmpty() && (itemKind == "task" || timeStr != null)
            Button(
                enabled = canSave,
                onClick = {
                    if (itemKind == "reminder") {
                        onSaveReminder(
                            ReminderDraft(
                                title = title.trim(),
                                category = parsed.reminderCategory,
                                callPerson = parsed.callPerson,
                                important = parsed.important,
                                behavior = reminderBehavior,
                                date = date.toString(),
                                time = timeStr ?: "09:00",
                            )
                        )
                    } else {
                        onSaveTask(
                            TaskDraft(
                                title = title.trim(),
                                dueDate = date.toString(),
                                startTime = timeStr,
                                priority = parsed.priority,
                                important = parsed.important,
                                taskType = parsed.taskType,
                                callPerson = parsed.callPerson,
                                repeatMode = parsed.repeatMode,
                                reminderMode = parsed.reminderMode,
                                customMinutes = parsed.customMinutes,
                                warn10mBefore = parsed.warn10mBefore,
                                notifyAtTime = parsed.reminderMode != AppConstants.REMINDER_NONE,
                            )
                        )
                    }
                },
            ) {
                Text(if (itemKind == "reminder") "Save Reminder" else "Save Task")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@Composable
fun CustomDateTimeDialog(
    title: String,
    initial: ZonedDateTime = TimeUtil.nowLocal().plusHours(1),
    onDismiss: () -> Unit,
    onConfirm: (ZonedDateTime) -> Unit,
) {
    val context = LocalContext.current
    var date by remember { mutableStateOf(initial.toLocalDate()) }
    var time by remember { mutableStateOf(initial.toLocalTime().withSecond(0).withNano(0)) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PickerChipButton(
                    label = TimeUtil.formatDateShort(date.toString()),
                    icon = Icons.Outlined.CalendarToday,
                    onClick = { showDatePicker(context, date) { date = it } },
                    modifier = Modifier.weight(1f),
                )
                PickerChipButton(
                    label = TimeUtil.formatTime12h(TimeUtil.formatTime24h(time)),
                    icon = Icons.Outlined.Schedule,
                    onClick = { showTimePicker(context, time) { time = it } },
                    modifier = Modifier.weight(1f),
                )
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(TimeUtil.combineLocal(date, time)) }) {
                Text("Set time")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TemplateEditorDialog(
    existing: TemplateRecord?,
    onDismiss: () -> Unit,
    onSave: (id: Long?, name: String, category: String, tasks: List<TemplateTaskSpec>) -> Unit,
) {
    val palette = MyDayColors.current
    var name by remember { mutableStateOf(existing?.name ?: "") }
    var category by remember { mutableStateOf(existing?.category ?: "Workday") }
    val items = remember {
        mutableStateListOf<TemplateTaskSpec>().apply {
            addAll(existing?.tasks ?: emptyList())
        }
    }
    var newTitle by remember { mutableStateOf("") }
    var newTime by remember { mutableStateOf("09:00") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (existing == null) "New Day Template" else "Edit Template") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("Template name") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppConstants.TEMPLATE_CATEGORIES.forEach { cat ->
                        FilterChip(selected = category == cat, onClick = { category = cat }, label = { Text(cat) })
                    }
                }
                HorizontalDivider()
                Text("Tasks in template (${items.size})", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                items.forEachIndexed { idx, spec ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "${spec.startTime?.let { TimeUtil.formatTime12h(it) + " · " } ?: ""}${spec.title}",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.weight(1f),
                        )
                        IconButton(onClick = { items.removeAt(idx) }) {
                            Icon(Icons.Outlined.Delete, null, tint = palette.danger)
                        }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    OutlinedTextField(
                        value = newTitle,
                        onValueChange = { newTitle = it },
                        label = { Text("Add task title") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedTextField(
                        value = newTime,
                        onValueChange = { newTime = it },
                        label = { Text("HH:MM") },
                        singleLine = true,
                        modifier = Modifier.width(80.dp),
                    )
                }
                OutlinedButton(
                    onClick = {
                        if (newTitle.isNotBlank()) {
                            items.add(
                                TemplateTaskSpec(
                                    title = newTitle.trim(),
                                    startTime = TimeUtil.parseTime(newTime)?.let { TimeUtil.formatTime24h(it) },
                                )
                            )
                            newTitle = ""
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Outlined.Add, null)
                    Spacer(Modifier.width(4.dp))
                    Text("Add to template")
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onSave(existing?.id, name.trim(), category, items.toList()) },
                enabled = name.isNotBlank() && items.isNotEmpty(),
            ) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsDialog(
    settings: AppSettings,
    notificationsPermitted: Boolean,
    onRequestNotificationPermission: () -> Unit,
    onLoadSampleDay: () -> Unit,
    onDismiss: () -> Unit,
    onSave: (AppSettings) -> Unit,
) {
    val context = LocalContext.current
    val palette = MyDayColors.current

    var notifOn by remember { mutableStateOf(settings.notificationsOn) }
    var theme by remember { mutableStateOf(settings.themeMode) }
    var morningOn by remember { mutableStateOf(settings.morningBriefOn) }
    var morningTime by remember { mutableStateOf(settings.morningBriefTime) }
    var eveningOn by remember { mutableStateOf(settings.eveningBriefOn) }
    var eveningTime by remember { mutableStateOf(settings.eveningBriefTime) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Settings") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Phone Notifications", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                        Text(
                            if (notificationsPermitted) "Permission granted" else "Permission needed for popups",
                            style = MaterialTheme.typography.bodySmall,
                            color = if (notificationsPermitted) palette.success else palette.warning,
                        )
                    }
                    Switch(checked = notifOn, onCheckedChange = { notifOn = it })
                }

                if (!notificationsPermitted) {
                    OutlinedButton(onClick = onRequestNotificationPermission, modifier = Modifier.fillMaxWidth()) {
                        Text("Allow Notification Permission")
                    }
                }

                HorizontalDivider()

                Text("Theme", style = MaterialTheme.typography.labelMedium, color = palette.textMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("system" to "System", "light" to "Light", "dark" to "Dark").forEach { (key, label) ->
                        FilterChip(selected = theme == key, onClick = { theme = key }, label = { Text(label) })
                    }
                }

                HorizontalDivider()

                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Morning Brief", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    Switch(checked = morningOn, onCheckedChange = { morningOn = it })
                }
                if (morningOn) {
                    PickerChipButton(
                        label = "At ${TimeUtil.formatTime12h(morningTime)}",
                        icon = Icons.Outlined.Schedule,
                        onClick = {
                            val init = TimeUtil.parseTime(morningTime) ?: LocalTime.of(8, 0)
                            showTimePicker(context, init) { morningTime = TimeUtil.formatTime24h(it) }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Evening Review", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    Switch(checked = eveningOn, onCheckedChange = { eveningOn = it })
                }
                if (eveningOn) {
                    PickerChipButton(
                        label = "At ${TimeUtil.formatTime12h(eveningTime)}",
                        icon = Icons.Outlined.Schedule,
                        onClick = {
                            val init = TimeUtil.parseTime(eveningTime) ?: LocalTime.of(20, 30)
                            showTimePicker(context, init) { eveningTime = TimeUtil.formatTime24h(it) }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                HorizontalDivider()
                Text(
                    "Local-only app · Timezone: ${TimeUtil.localZone().id}",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                )
                OutlinedButton(
                    onClick = {
                        onLoadSampleDay()
                        onDismiss()
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Load sample day")
                }
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    onSave(
                        AppSettings(
                            notificationsOn = notifOn,
                            themeMode = theme,
                            morningBriefOn = morningOn,
                            morningBriefTime = morningTime,
                            eveningBriefOn = eveningOn,
                            eveningBriefTime = eveningTime,
                        )
                    )
                }
            ) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
