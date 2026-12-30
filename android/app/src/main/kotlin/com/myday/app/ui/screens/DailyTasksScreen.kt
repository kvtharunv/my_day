package com.myday.app.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material.icons.outlined.PlayArrow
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.TaskRecord
import com.myday.app.domain.TemplateRecord
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.MyDayUiState
import com.myday.app.ui.components.SectionHeader
import com.myday.app.ui.components.StatusBadge
import com.myday.app.ui.theme.MyDayColors

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DailyTasksScreen(
    state: MyDayUiState,
    onAddDailyTask: () -> Unit,
    onEditTask: (TaskRecord) -> Unit,
    onTogglePaused: (Long, Boolean) -> Unit,
    onDeleteTask: (Long) -> Unit,
    onCreateTemplate: () -> Unit,
    onEditTemplate: (TemplateRecord) -> Unit,
    onDeleteTemplate: (Long) -> Unit,
    onApplyTemplateToday: (Long) -> Unit,
    onApplyTemplateTomorrow: (Long) -> Unit,
) {
    val palette = MyDayColors.current

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item {
            SectionHeader(
                title = "Repeating Daily Tasks",
                count = state.dailyTasks.size,
                accent = palette.violet,
                trailing = {
                    TextButton(onClick = onAddDailyTask) {
                        Icon(Icons.Outlined.Add, null)
                        Spacer(Modifier.width(4.dp))
                        Text("Add")
                    }
                },
            )
        }

        if (state.dailyTasks.isEmpty()) {
            item {
                Text(
                    "No repeating routines yet. Add a daily, weekday, or weekly task.",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                )
            }
        } else {
            items(state.dailyTasks, key = { "dt-${it.id}" }) { task ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, if (task.isPaused) palette.cardBorder else palette.violet.copy(alpha = 0.4f)),
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                task.title,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.SemiBold,
                                color = if (task.isPaused) palette.textMuted else palette.text,
                            )
                            Spacer(Modifier.height(4.dp))
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                StatusBadge(AppConstants.repeatLabel(task.repeatMode), palette.violetSoft, palette.violet)
                                if (task.startTime != null) {
                                    StatusBadge(TimeUtil.formatTime12h(task.startTime), palette.accentSoft, palette.accent)
                                }
                                if (task.isPaused) {
                                    StatusBadge("Paused", palette.warningSoft, palette.warning)
                                }
                            }
                        }
                        IconButton(onClick = { onTogglePaused(task.id, !task.isPaused) }) {
                            Icon(
                                if (task.isPaused) Icons.Outlined.PlayArrow else Icons.Outlined.Pause,
                                contentDescription = if (task.isPaused) "Resume" else "Pause",
                                tint = palette.accent,
                            )
                        }
                        IconButton(onClick = { onEditTask(task) }) {
                            Icon(Icons.Outlined.Edit, "Edit", tint = palette.textMuted)
                        }
                        IconButton(onClick = { onDeleteTask(task.id) }) {
                            Icon(Icons.Outlined.Delete, "Delete", tint = palette.danger)
                        }
                    }
                }
            }
        }

        item {
            Spacer(Modifier.height(8.dp))
            SectionHeader(
                title = "Day Templates",
                count = state.templates.size,
                accent = palette.accent,
                trailing = {
                    TextButton(onClick = onCreateTemplate) {
                        Icon(Icons.Outlined.Add, null)
                        Spacer(Modifier.width(4.dp))
                        Text("New")
                    }
                },
            )
        }

        if (state.templates.isEmpty()) {
            item {
                Text(
                    "Save reusable lists of tasks (e.g. Workday, Holiday) to apply to any day in one tap.",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                )
            }
        } else {
            items(state.templates, key = { "tmpl-${it.id}" }) { tmpl ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(tmpl.name, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
                                Text(
                                    "${tmpl.category} · ${tmpl.tasks.size} task(s)",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = palette.textMuted,
                                )
                            }
                            IconButton(onClick = { onEditTemplate(tmpl) }) {
                                Icon(Icons.Outlined.Edit, "Edit", tint = palette.textMuted)
                            }
                            IconButton(onClick = { onDeleteTemplate(tmpl.id) }) {
                                Icon(Icons.Outlined.Delete, "Delete", tint = palette.danger)
                            }
                        }
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = { onApplyTemplateToday(tmpl.id) },
                                modifier = Modifier.weight(1f),
                            ) { Text("Apply Today", fontSize = 12.sp) }
                            OutlinedButton(
                                onClick = { onApplyTemplateTomorrow(tmpl.id) },
                                modifier = Modifier.weight(1f),
                            ) { Text("Apply Tomorrow", fontSize = 12.sp) }
                        }
                    }
                }
            }
        }
    }
}
