package com.myday.app.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskOccurrence
import com.myday.app.ui.MyDayUiState
import com.myday.app.ui.components.BriefCard
import com.myday.app.ui.components.QuickAddBar
import com.myday.app.ui.components.ReminderCard
import com.myday.app.ui.components.SectionHeader
import com.myday.app.ui.components.TaskCard
import com.myday.app.ui.theme.MyDayColors

@Composable
fun TodayScreen(
    state: MyDayUiState,
    onQuickAddSubmit: (String) -> Unit,
    onToggleTaskDone: (TaskOccurrence, Boolean) -> Unit,
    onEditTask: (TaskOccurrence) -> Unit,
    onDeleteTask: (Long) -> Unit,
    onMoveTaskToToday: (Long) -> Unit,
    onMoveTaskToTomorrow: (Long) -> Unit,
    onSkipTask: (TaskOccurrence) -> Unit,
    onReminderDone: (Long) -> Unit,
    onReminderNext: (Long, String) -> Unit,
    onReminderCustomNext: (ReminderRecord) -> Unit,
    onEditReminder: (ReminderRecord) -> Unit,
    onDeleteReminder: (Long) -> Unit,
    onLoadSampleDay: () -> Unit,
) {
    val palette = MyDayColors.current
    var quickAddText by remember { mutableStateOf("") }

    val scheduled = state.todayOccurrences.filter { !it.isSkipped }
    val doneCount = scheduled.count { it.isDone }
    val progress = if (scheduled.isEmpty()) 0f else doneCount.toFloat() / scheduled.size.toFloat()
    val oneTimeToday = state.todayOccurrences.filter { it.task.repeatMode == AppConstants.REPEAT_ONCE && !it.isSkipped }
    val dailyToday = state.todayOccurrences.filter { it.task.repeatMode != AppConstants.REPEAT_ONCE && !it.isSkipped }
    val todayNonAttentionRems = state.todayReminders.filter { r -> state.attentionReminders.none { it.id == r.id } }

    val isEmpty = scheduled.isEmpty() && state.pendingPastTasks.isEmpty() &&
        state.attentionReminders.isEmpty() && state.todayReminders.isEmpty()

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        // Progress Card
        item {
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                color = palette.surface,
                border = BorderStroke(1.dp, palette.cardBorder),
            ) {
                Column(modifier = Modifier.padding(14.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Today's Progress",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.Bold,
                            color = palette.text,
                        )
                        Text(
                            text = "$doneCount / ${scheduled.size} done",
                            style = MaterialTheme.typography.labelMedium,
                            color = palette.accent,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Spacer(Modifier.height(8.dp))
                    LinearProgressIndicator(
                        progress = { progress },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(8.dp)
                            .clip(RoundedCornerShape(4.dp)),
                        color = if (progress >= 1f && scheduled.isNotEmpty()) palette.success else palette.accent,
                        trackColor = palette.surfaceAlt,
                    )
                    if (state.pendingPastTasks.isNotEmpty() || state.attentionReminders.isNotEmpty()) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = buildString {
                                if (state.pendingPastTasks.isNotEmpty()) {
                                    append("${state.pendingPastTasks.size} overdue task(s)")
                                }
                                if (state.pendingPastTasks.isNotEmpty() && state.attentionReminders.isNotEmpty()) {
                                    append(" · ")
                                }
                                if (state.attentionReminders.isNotEmpty()) {
                                    append("${state.attentionReminders.size} reminder(s) need action")
                                }
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = palette.danger,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }
        }

        // Quick Add
        item {
            QuickAddBar(
                value = quickAddText,
                onValueChange = { quickAddText = it },
                onSubmit = {
                    val text = quickAddText.trim()
                    if (text.isNotEmpty()) {
                        onQuickAddSubmit(text)
                        quickAddText = ""
                    }
                },
            )
        }

        // Brief cards
        state.morningBrief?.let { brief ->
            item { BriefCard(brief) }
        }
        state.eveningBrief?.let { brief ->
            item { BriefCard(brief) }
        }

        // Attention Reminders (Waiting choice + pending from before)
        if (state.attentionReminders.isNotEmpty()) {
            item {
                SectionHeader("Needs Attention", state.attentionReminders.size, accent = palette.warning)
            }
            items(state.attentionReminders, key = { "attn-${it.id}" }) { rem ->
                val isPast = rem.fireAt.take(10) < state.today.toString()
                ReminderCard(
                    rem = rem,
                    isPastPending = isPast,
                    onDone = { onReminderDone(rem.id) },
                    onNextChoice = { choice -> onReminderNext(rem.id, choice) },
                    onCustomNext = { onReminderCustomNext(rem) },
                    onEdit = { onEditReminder(rem) },
                    onDelete = { onDeleteReminder(rem.id) },
                )
            }
        }

        // Overdue compulsory tasks
        if (state.pendingPastTasks.isNotEmpty()) {
            item {
                SectionHeader("Overdue Compulsory Tasks", state.pendingPastTasks.size, accent = palette.danger)
            }
            items(state.pendingPastTasks, key = { "overdue-${it.task.id}-${it.occurrenceDate}" }) { occ ->
                TaskCard(
                    occ = occ,
                    isOverdue = true,
                    onToggleDone = { done -> onToggleTaskDone(occ, done) },
                    onEdit = { onEditTask(occ) },
                    onDelete = { onDeleteTask(occ.task.id) },
                    onMoveToToday = { onMoveTaskToToday(occ.task.id) },
                    onMoveToTomorrow = { onMoveTaskToTomorrow(occ.task.id) },
                    onSkip = { onSkipTask(occ) },
                )
            }
        }

        // Today's one-time tasks
        if (oneTimeToday.isNotEmpty()) {
            item {
                SectionHeader("Tasks Today", oneTimeToday.size, accent = palette.accent)
            }
            items(oneTimeToday, key = { "task-${it.task.id}-${it.occurrenceDate}" }) { occ ->
                TaskCard(
                    occ = occ,
                    onToggleDone = { done -> onToggleTaskDone(occ, done) },
                    onEdit = { onEditTask(occ) },
                    onDelete = { onDeleteTask(occ.task.id) },
                    onMoveToTomorrow = { onMoveTaskToTomorrow(occ.task.id) },
                    onSkip = { onSkipTask(occ) },
                )
            }
        }

        // Today's flexible reminders
        if (todayNonAttentionRems.isNotEmpty()) {
            item {
                SectionHeader("Reminders Today (Flexible)", todayNonAttentionRems.size, accent = palette.reminder)
            }
            items(todayNonAttentionRems, key = { "rem-${it.id}" }) { rem ->
                ReminderCard(
                    rem = rem,
                    onDone = { onReminderDone(rem.id) },
                    onNextChoice = { choice -> onReminderNext(rem.id, choice) },
                    onCustomNext = { onReminderCustomNext(rem) },
                    onEdit = { onEditReminder(rem) },
                    onDelete = { onDeleteReminder(rem.id) },
                )
            }
        }

        // Today's repeating tasks
        if (dailyToday.isNotEmpty()) {
            item {
                SectionHeader("Daily Tasks Today", dailyToday.size, accent = palette.violet)
            }
            items(dailyToday, key = { "daily-${it.task.id}-${it.occurrenceDate}" }) { occ ->
                TaskCard(
                    occ = occ,
                    onToggleDone = { done -> onToggleTaskDone(occ, done) },
                    onEdit = { onEditTask(occ) },
                    onDelete = { onDeleteTask(occ.task.id) },
                    onSkip = { onSkipTask(occ) },
                )
            }
        }

        if (isEmpty) {
            item {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 24.dp),
                    shape = RoundedCornerShape(16.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Column(
                        modifier = Modifier.padding(24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text(
                            text = "Nothing scheduled for today",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            color = palette.text,
                        )
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "Tap + to add a task, use Quick Add above, or load a sample day to try everything out.",
                            style = MaterialTheme.typography.bodySmall,
                            color = palette.textMuted,
                        )
                        Spacer(Modifier.height(14.dp))
                        OutlinedButton(onClick = onLoadSampleDay) {
                            Text("Load sample day")
                        }
                    }
                }
            }
        }
    }
}
