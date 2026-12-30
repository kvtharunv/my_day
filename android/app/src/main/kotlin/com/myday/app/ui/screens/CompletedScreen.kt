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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.MyDayUiState
import com.myday.app.ui.components.SectionHeader
import com.myday.app.ui.theme.MyDayColors

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CompletedScreen(
    state: MyDayUiState,
    onSearchChange: (String) -> Unit,
    onRangeChange: (String) -> Unit,
    onReopenTask: (Long, String) -> Unit,
    onExportBackup: () -> Unit,
) {
    val palette = MyDayColors.current

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item {
            OutlinedTextField(
                value = state.completedSearch,
                onValueChange = onSearchChange,
                leadingIcon = { Icon(Icons.Outlined.Search, null) },
                placeholder = { Text("Search completed tasks & reminders") },
                singleLine = true,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            )
        }

        item {
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                listOf("all" to "All", "today" to "Today", "7d" to "7 days", "30d" to "30 days").forEach { (key, label) ->
                    FilterChip(
                        selected = state.completedRange == key,
                        onClick = { onRangeChange(key) },
                        label = { Text(label) },
                    )
                }
            }
        }

        item {
            OutlinedButton(
                onClick = onExportBackup,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(Icons.Outlined.Download, null)
                Spacer(Modifier.width(8.dp))
                Text("Export JSON Backup")
            }
        }

        item {
            Text(
                "${state.completedTasks.size} completed task(s) · ${state.completedFilteredReminders.size} finished reminder(s)",
                style = MaterialTheme.typography.bodySmall,
                color = palette.textMuted,
            )
        }

        if (state.completedTasks.isNotEmpty()) {
            item { SectionHeader("Completed Tasks", state.completedTasks.size, accent = palette.success) }
            items(state.completedTasks, key = { "ct-${it.task.id}-${it.occurrenceDate}" }) { occ ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                occ.task.title,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                                textDecoration = TextDecoration.LineThrough,
                                color = palette.textMuted,
                            )
                            Text(
                                "${TimeUtil.formatDateShort(occ.occurrenceDate)} · ${occ.task.taskType}" +
                                    (if (occ.task.repeatMode != AppConstants.REPEAT_ONCE) " · ${AppConstants.repeatLabel(occ.task.repeatMode)}" else ""),
                                style = MaterialTheme.typography.bodySmall,
                                color = palette.textMuted,
                            )
                        }
                        TextButton(onClick = { onReopenTask(occ.task.id, occ.occurrenceDate) }) {
                            Text("Reopen")
                        }
                    }
                }
            }
        }

        if (state.completedFilteredReminders.isNotEmpty()) {
            item { SectionHeader("Finished & One-Time Reminders", state.completedFilteredReminders.size, accent = palette.reminder) }
            items(state.completedFilteredReminders, key = { "cr-${it.id}" }) { rem ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(rem.title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                        val stLabel = if (rem.status == AppConstants.REMINDER_STATUS_REMOVED) "Removed after popup" else "Done"
                        Text(
                            "${rem.category} · $stLabel · ${TimeUtil.formatFireAtShort(rem.lastFiredAt ?: rem.completedAt ?: rem.fireAt)}",
                            style = MaterialTheme.typography.bodySmall,
                            color = palette.textMuted,
                        )
                    }
                }
            }
        }

        if (state.completedTasks.isEmpty() && state.completedFilteredReminders.isEmpty()) {
            item {
                Text(
                    "No completed items match the current filter.",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                    modifier = Modifier.padding(top = 8.dp),
                )
            }
        }
    }
}
