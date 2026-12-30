package com.myday.app.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.CalendarMonth
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.NotificationsActive
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.Repeat
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Today
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.AppTab
import com.myday.app.domain.QuickAddParseResult
import com.myday.app.domain.ReminderDraft
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskDraft
import com.myday.app.domain.TemplateRecord
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.components.CustomDateTimeDialog
import com.myday.app.ui.components.QuickAddPreviewDialog
import com.myday.app.ui.components.ReminderEditorDialog
import com.myday.app.ui.components.SettingsDialog
import com.myday.app.ui.components.TaskEditorDialog
import com.myday.app.ui.components.TemplateEditorDialog
import com.myday.app.ui.screens.CalendarScreen
import com.myday.app.ui.screens.CompletedScreen
import com.myday.app.ui.screens.DailyTasksScreen
import com.myday.app.ui.screens.RemindersScreen
import com.myday.app.ui.screens.TodayScreen
import com.myday.app.ui.theme.MyDayColors
import java.time.LocalTime

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MyDayAppScreen(
    state: MyDayUiState,
    viewModel: MyDayViewModel,
    notificationsPermitted: Boolean,
    onRequestNotificationPermission: () -> Unit,
) {
    val palette = MyDayColors.current
    val snackbarHostState = remember { SnackbarHostState() }

    var taskDraft by remember { mutableStateOf<TaskDraft?>(null) }
    var reminderDraft by remember { mutableStateOf<ReminderDraft?>(null) }
    var quickAddResult by remember { mutableStateOf<QuickAddParseResult?>(null) }
    var customNextReminder by remember { mutableStateOf<ReminderRecord?>(null) }
    var editingTemplate by remember { mutableStateOf<TemplateRecord?>(null) }
    var showTemplateDialog by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(false) }

    val backupLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/json"),
    ) { uri ->
        if (uri != null) viewModel.exportBackupToUri(uri)
    }

    LaunchedEffect(state.statusMessage) {
        val msg = state.statusMessage ?: return@LaunchedEffect
        snackbarHostState.showSnackbar(msg)
        viewModel.consumeMessage()
    }

    Scaffold(
        containerColor = palette.bg,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = palette.surface,
                    titleContentColor = palette.text,
                ),
                title = {
                    Column {
                        Text(AppConstants.APP_NAME, fontWeight = FontWeight.Bold, fontSize = 19.sp)
                        Text(
                            TimeUtil.formatDateHeader(state.today),
                            style = MaterialTheme.typography.labelSmall,
                            color = palette.textMuted,
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { showSettings = true }) {
                        Icon(
                            imageVector = if (state.settings.notificationsOn && notificationsPermitted) {
                                Icons.Outlined.NotificationsActive
                            } else {
                                Icons.Outlined.NotificationsOff
                            },
                            contentDescription = "Notification status",
                            tint = if (state.settings.notificationsOn && notificationsPermitted) {
                                palette.reminder
                            } else {
                                palette.warning
                            },
                        )
                    }
                    IconButton(
                        onClick = {
                            val defaultTime = TimeUtil.formatTime24h(
                                TimeUtil.nowLocal().toLocalTime().plusHours(1).withMinute(0),
                            )
                            reminderDraft = ReminderDraft(
                                date = if (state.selectedTab == AppTab.CALENDAR) state.selectedDate.toString() else state.today.toString(),
                                time = defaultTime,
                            )
                        }
                    ) {
                        Icon(Icons.Outlined.Add, contentDescription = "Add flexible reminder", tint = palette.reminder)
                    }
                    IconButton(onClick = { showSettings = true }) {
                        Icon(Icons.Outlined.Settings, contentDescription = "Settings", tint = palette.textMuted)
                    }
                },
            )
        },
        floatingActionButton = {
            if (state.selectedTab == AppTab.TODAY || state.selectedTab == AppTab.CALENDAR || state.selectedTab == AppTab.DAILY) {
                FloatingActionButton(
                    onClick = {
                        taskDraft = TaskDraft(
                            dueDate = if (state.selectedTab == AppTab.CALENDAR) state.selectedDate.toString() else state.today.toString(),
                            repeatMode = if (state.selectedTab == AppTab.DAILY) AppConstants.REPEAT_DAILY else AppConstants.REPEAT_ONCE,
                        )
                    },
                    containerColor = palette.accent,
                    contentColor = Color.White,
                ) {
                    Icon(Icons.Outlined.Add, contentDescription = "Add task")
                }
            } else if (state.selectedTab == AppTab.REMINDERS) {
                FloatingActionButton(
                    onClick = {
                        val defaultTime = TimeUtil.formatTime24h(
                            TimeUtil.nowLocal().toLocalTime().plusHours(1).withMinute(0),
                        )
                        reminderDraft = ReminderDraft(date = state.today.toString(), time = defaultTime)
                    },
                    containerColor = palette.reminder,
                    contentColor = Color.White,
                ) {
                    Icon(Icons.Outlined.NotificationsActive, contentDescription = "Add reminder")
                }
            }
        },
        bottomBar = {
            NavigationBar(containerColor = palette.surface) {
                val tabs = listOf(
                    AppTab.TODAY to Icons.Outlined.Today,
                    AppTab.CALENDAR to Icons.Outlined.CalendarMonth,
                    AppTab.DAILY to Icons.Outlined.Repeat,
                    AppTab.REMINDERS to Icons.Outlined.NotificationsActive,
                    AppTab.COMPLETED to Icons.Outlined.CheckCircle,
                )
                tabs.forEach { (tab, icon) ->
                    NavigationBarItem(
                        selected = state.selectedTab == tab,
                        onClick = { viewModel.selectTab(tab) },
                        icon = { Icon(icon, contentDescription = tab.label) },
                        label = { Text(tab.label, maxLines = 1, fontSize = 11.sp) },
                    )
                }
            }
        },
    ) { padding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
        ) {
            when (state.selectedTab) {
                AppTab.TODAY -> TodayScreen(
                    state = state,
                    onQuickAddSubmit = { input -> quickAddResult = viewModel.parseQuickAdd(input) },
                    onToggleTaskDone = { occ, done -> viewModel.toggleTaskDone(occ.task.id, occ.occurrenceDate, done) },
                    onEditTask = { occ -> taskDraft = occ.task.toDraft() },
                    onDeleteTask = viewModel::deleteTask,
                    onMoveTaskToToday = { id -> viewModel.moveTaskToDate(id, state.today.toString()) },
                    onMoveTaskToTomorrow = { id -> viewModel.moveTaskToDate(id, state.today.plusDays(1).toString()) },
                    onSkipTask = { occ -> viewModel.skipTask(occ.task.id, occ.occurrenceDate) },
                    onReminderDone = viewModel::markReminderDone,
                    onReminderNext = { id, choice -> viewModel.scheduleReminderChoice(id, choice) },
                    onReminderCustomNext = { customNextReminder = it },
                    onEditReminder = { reminderDraft = it.toDraft() },
                    onDeleteReminder = viewModel::deleteReminder,
                    onLoadSampleDay = viewModel::loadSampleDay,
                )

                AppTab.CALENDAR -> CalendarScreen(
                    state = state,
                    onSelectDate = viewModel::selectCalendarDate,
                    onChangeMonth = viewModel::changeMonth,
                    onAddTaskForDate = { d -> taskDraft = TaskDraft(dueDate = d.toString()) },
                    onAddReminderForDate = { d ->
                        reminderDraft = ReminderDraft(date = d.toString(), time = "09:00")
                    },
                    onToggleTaskDone = { occ, done -> viewModel.toggleTaskDone(occ.task.id, occ.occurrenceDate, done) },
                    onEditTask = { occ -> taskDraft = occ.task.toDraft() },
                    onDeleteTask = viewModel::deleteTask,
                    onReminderDone = viewModel::markReminderDone,
                    onReminderNext = { id, choice -> viewModel.scheduleReminderChoice(id, choice) },
                    onReminderCustomNext = { customNextReminder = it },
                    onEditReminder = { reminderDraft = it.toDraft() },
                    onDeleteReminder = viewModel::deleteReminder,
                )

                AppTab.DAILY -> DailyTasksScreen(
                    state = state,
                    onAddDailyTask = {
                        taskDraft = TaskDraft(dueDate = state.today.toString(), repeatMode = AppConstants.REPEAT_DAILY)
                    },
                    onEditTask = { taskDraft = it.toDraft() },
                    onTogglePaused = viewModel::setTaskPaused,
                    onDeleteTask = viewModel::deleteTask,
                    onCreateTemplate = {
                        editingTemplate = null
                        showTemplateDialog = true
                    },
                    onEditTemplate = { tmpl ->
                        editingTemplate = tmpl
                        showTemplateDialog = true
                    },
                    onDeleteTemplate = viewModel::deleteTemplate,
                    onApplyTemplateToday = { id -> viewModel.applyTemplate(id, state.today) },
                    onApplyTemplateTomorrow = { id -> viewModel.applyTemplate(id, state.today.plusDays(1)) },
                )

                AppTab.REMINDERS -> RemindersScreen(
                    state = state,
                    onToggleShowFinished = viewModel::setShowFinishedReminders,
                    onDone = viewModel::markReminderDone,
                    onNextChoice = { id, choice -> viewModel.scheduleReminderChoice(id, choice) },
                    onCustomNext = { customNextReminder = it },
                    onEdit = { reminderDraft = it.toDraft() },
                    onDelete = viewModel::deleteReminder,
                )

                AppTab.COMPLETED -> CompletedScreen(
                    state = state,
                    onSearchChange = { viewModel.setCompletedFilter(search = it) },
                    onRangeChange = { viewModel.setCompletedFilter(range = it) },
                    onReopenTask = { tid, occDate -> viewModel.toggleTaskDone(tid, occDate, false) },
                    onExportBackup = {
                        backupLauncher.launch("my-day-backup-${TimeUtil.backupStamp()}.json")
                    },
                )
            }
        }
    }

    taskDraft?.let { draft ->
        TaskEditorDialog(
            initial = draft,
            onDismiss = { taskDraft = null },
            onSave = { saved ->
                viewModel.saveTask(saved)
                taskDraft = null
            },
        )
    }

    reminderDraft?.let { draft ->
        ReminderEditorDialog(
            initial = draft,
            onDismiss = { reminderDraft = null },
            onSave = { saved ->
                viewModel.saveReminder(saved)
                reminderDraft = null
            },
        )
    }

    quickAddResult?.let { parsed ->
        QuickAddPreviewDialog(
            parsed = parsed,
            onDismiss = { quickAddResult = null },
            onSaveTask = { draft ->
                viewModel.saveTask(draft, message = "Task added from Quick Add")
                quickAddResult = null
            },
            onSaveReminder = { draft ->
                viewModel.saveReminder(draft, message = "Reminder added from Quick Add")
                quickAddResult = null
            },
        )
    }

    customNextReminder?.let { rem ->
        val initialDt = TimeUtil.parseIsoLocal(rem.fireAt) ?: TimeUtil.nowLocal().plusHours(1)
        CustomDateTimeDialog(
            title = "Next reminder for \"${rem.title}\"",
            initial = if (initialDt.isAfter(TimeUtil.nowLocal())) initialDt else TimeUtil.nowLocal().plusHours(1),
            onDismiss = { customNextReminder = null },
            onConfirm = { chosen ->
                viewModel.scheduleReminderChoice(rem.id, "custom", chosen)
                customNextReminder = null
            },
        )
    }

    if (showTemplateDialog) {
        TemplateEditorDialog(
            existing = editingTemplate,
            onDismiss = { showTemplateDialog = false },
            onSave = { id, name, category, tasks ->
                viewModel.saveTemplate(id, name, category, tasks)
                showTemplateDialog = false
            },
        )
    }

    if (showSettings) {
        SettingsDialog(
            settings = state.settings,
            notificationsPermitted = notificationsPermitted,
            onRequestNotificationPermission = onRequestNotificationPermission,
            onLoadSampleDay = viewModel::loadSampleDay,
            onDismiss = { showSettings = false },
            onSave = { updated ->
                viewModel.updateSettings(updated)
                showSettings = false
            },
        )
    }
}

private fun com.myday.app.domain.TaskRecord.toDraft() = TaskDraft(
    id = id,
    title = title,
    notes = notes,
    dueDate = dueDate,
    startTime = startTime,
    priority = priority,
    important = important,
    taskType = taskType,
    callPerson = callPerson,
    callPhone = callPhone,
    repeatMode = repeatMode,
    reminderMode = reminderMode,
    customMinutes = customMinutes,
    reminderBehavior = reminderBehavior,
    warn10mBefore = warn10mBefore,
    notifyAtTime = notifyAtTime,
)

private fun ReminderRecord.toDraft(): ReminderDraft {
    val dt = TimeUtil.parseIsoLocal(fireAt)
    val d = dt?.toLocalDate()?.toString() ?: TimeUtil.todayIso()
    val t = dt?.toLocalTime()?.let { TimeUtil.formatTime24h(it) } ?: TimeUtil.formatTime24h(LocalTime.of(9, 0))
    return ReminderDraft(
        id = id,
        title = title,
        category = category,
        notes = notes,
        callPerson = callPerson,
        callPhone = callPhone,
        important = important,
        behavior = behavior,
        date = d,
        time = t,
    )
}
