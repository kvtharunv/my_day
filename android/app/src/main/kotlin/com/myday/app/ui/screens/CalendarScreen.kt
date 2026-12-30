package com.myday.app.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskOccurrence
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.MyDayUiState
import com.myday.app.ui.components.ReminderCard
import com.myday.app.ui.components.SectionHeader
import com.myday.app.ui.components.TaskCard
import com.myday.app.ui.theme.MyDayColors
import java.time.LocalDate

@Composable
fun CalendarScreen(
    state: MyDayUiState,
    onSelectDate: (LocalDate) -> Unit,
    onChangeMonth: (Long) -> Unit,
    onAddTaskForDate: (LocalDate) -> Unit,
    onAddReminderForDate: (LocalDate) -> Unit,
    onToggleTaskDone: (TaskOccurrence, Boolean) -> Unit,
    onEditTask: (TaskOccurrence) -> Unit,
    onDeleteTask: (Long) -> Unit,
    onReminderDone: (Long) -> Unit,
    onReminderNext: (Long, String) -> Unit,
    onReminderCustomNext: (ReminderRecord) -> Unit,
    onEditReminder: (ReminderRecord) -> Unit,
    onDeleteReminder: (Long) -> Unit,
) {
    val palette = MyDayColors.current
    val firstDay = state.visibleMonth.atDay(1)
    val startOffset = (firstDay.dayOfWeek.value - 1) // Mon = 0 .. Sun = 6
    val totalDays = state.visibleMonth.lengthOfMonth()
    val weeks = ((startOffset + totalDays + 6) / 7)

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item {
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                color = palette.surface,
                border = BorderStroke(1.dp, palette.cardBorder),
            ) {
                Column(modifier = Modifier.padding(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        IconButton(onClick = { onChangeMonth(-1) }) {
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowLeft, "Previous month")
                        }
                        Text(
                            text = TimeUtil.formatMonthYear(firstDay),
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.weight(1f),
                            textAlign = TextAlign.Center,
                        )
                        TextButton(onClick = { onSelectDate(state.today) }) {
                            Text("Today", fontSize = 12.sp)
                        }
                        IconButton(onClick = { onChangeMonth(1) }) {
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, "Next month")
                        }
                    }

                    Row(modifier = Modifier.fillMaxWidth()) {
                        listOf("M", "T", "W", "T", "F", "S", "S").forEach { d ->
                            Text(
                                text = d,
                                modifier = Modifier.weight(1f),
                                textAlign = TextAlign.Center,
                                style = MaterialTheme.typography.labelSmall,
                                color = palette.textMuted,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                    Spacer(Modifier.height(6.dp))

                    for (w in 0 until weeks) {
                        Row(modifier = Modifier.fillMaxWidth()) {
                            for (dow in 0 until 7) {
                                val cellIndex = w * 7 + dow
                                val dayNum = cellIndex - startOffset + 1
                                if (dayNum in 1..totalDays) {
                                    val cellDate = state.visibleMonth.atDay(dayNum)
                                    val iso = cellDate.toString()
                                    val isSelected = cellDate == state.selectedDate
                                    val isToday = cellDate == state.today
                                    val taskCnt = state.monthTaskCounts[iso] ?: 0
                                    val remCnt = state.monthReminderCounts[iso] ?: 0

                                    Box(
                                        modifier = Modifier
                                            .weight(1f)
                                            .aspectRatio(1f)
                                            .padding(2.dp)
                                            .clip(RoundedCornerShape(10.dp))
                                            .background(if (isSelected) palette.accent else Color.Transparent)
                                            .border(
                                                width = if (isToday && !isSelected) 1.5.dp else 0.dp,
                                                color = if (isToday && !isSelected) palette.accent else Color.Transparent,
                                                shape = RoundedCornerShape(10.dp),
                                            )
                                            .clickable { onSelectDate(cellDate) },
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                            Text(
                                                text = "$dayNum",
                                                fontSize = 13.sp,
                                                fontWeight = if (isSelected || isToday) FontWeight.Bold else FontWeight.Normal,
                                                color = if (isSelected) Color.White else palette.text,
                                            )
                                            if (taskCnt > 0 || remCnt > 0) {
                                                Spacer(Modifier.height(2.dp))
                                                Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                                                    if (taskCnt > 0) {
                                                        Box(
                                                            modifier = Modifier
                                                                .size(5.dp)
                                                                .clip(CircleShape)
                                                                .background(if (isSelected) Color.White else palette.accent),
                                                        )
                                                    }
                                                    if (remCnt > 0) {
                                                        Box(
                                                            modifier = Modifier
                                                                .size(5.dp)
                                                                .clip(CircleShape)
                                                                .background(if (isSelected) Color(0xFF99F6E4) else palette.reminder),
                                                        )
                                                    }
                                                }
                                            }
                                        }
                                    }
                                } else {
                                    Box(modifier = Modifier.weight(1f).aspectRatio(1f))
                                }
                            }
                        }
                    }
                }
            }
        }

        item {
            SectionHeader(TimeUtil.formatDateHeader(state.selectedDate))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = { onAddTaskForDate(state.selectedDate) },
                    modifier = Modifier.weight(1f),
                ) { Text("+ Task") }
                OutlinedButton(
                    onClick = { onAddReminderForDate(state.selectedDate) },
                    modifier = Modifier.weight(1f),
                ) { Text("+ Reminder") }
            }
        }

        val openOrDone = state.selectedDateOccurrences.filter { !it.isSkipped }
        if (openOrDone.isEmpty() && state.selectedDateReminders.isEmpty()) {
            item {
                Text(
                    text = "No tasks or reminders on this date.",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                    modifier = Modifier.padding(top = 8.dp),
                )
            }
        } else {
            items(openOrDone, key = { "cal-t-${it.task.id}-${it.occurrenceDate}" }) { occ ->
                TaskCard(
                    occ = occ,
                    onToggleDone = { done -> onToggleTaskDone(occ, done) },
                    onEdit = { onEditTask(occ) },
                    onDelete = { onDeleteTask(occ.task.id) },
                )
            }
            items(state.selectedDateReminders, key = { "cal-r-${it.id}" }) { rem ->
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
    }
}
