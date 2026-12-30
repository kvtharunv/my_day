package com.myday.app.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.MyDayUiState
import com.myday.app.ui.components.ReminderCard
import com.myday.app.ui.components.SectionHeader
import com.myday.app.ui.theme.MyDayColors

@Composable
fun RemindersScreen(
    state: MyDayUiState,
    onToggleShowFinished: (Boolean) -> Unit,
    onDone: (Long) -> Unit,
    onNextChoice: (Long, String) -> Unit,
    onCustomNext: (ReminderRecord) -> Unit,
    onEdit: (ReminderRecord) -> Unit,
    onDelete: (Long) -> Unit,
) {
    val palette = MyDayColors.current
    val todayStr = state.today.toString()
    val tomorrowStr = state.today.plusDays(1).toString()

    val pending = state.activeReminders.filter { it.fireAt.take(10) < todayStr }
    val today = state.activeReminders.filter { it.fireAt.take(10) == todayStr }
    val tomorrow = state.activeReminders.filter { it.fireAt.take(10) == tomorrowStr }
    val upcoming = state.activeReminders.filter { it.fireAt.take(10) > tomorrowStr }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "${state.activeReminders.size} active flexible reminder(s)",
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.textMuted,
                    modifier = Modifier.weight(1f),
                )
                Checkbox(
                    checked = state.showFinishedReminders,
                    onCheckedChange = onToggleShowFinished,
                )
                Text("Show finished", style = MaterialTheme.typography.bodySmall)
            }
        }

        if (state.activeReminders.isEmpty()) {
            item {
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Text(
                        "No active reminders. Tap the bell button in the header to add a flexible reminder.",
                        style = MaterialTheme.typography.bodySmall,
                        color = palette.textMuted,
                        modifier = Modifier.padding(20.dp),
                    )
                }
            }
        }

        if (pending.isNotEmpty()) {
            item { SectionHeader("Pending from before", pending.size, accent = palette.danger) }
            items(pending, key = { "rp-${it.id}" }) { rem ->
                ReminderCard(
                    rem = rem,
                    isPastPending = true,
                    onDone = { onDone(rem.id) },
                    onNextChoice = { onNextChoice(rem.id, it) },
                    onCustomNext = { onCustomNext(rem) },
                    onEdit = { onEdit(rem) },
                    onDelete = { onDelete(rem.id) },
                )
            }
        }

        if (today.isNotEmpty()) {
            item { SectionHeader("Today", today.size, accent = palette.reminder) }
            items(today, key = { "rt-${it.id}" }) { rem ->
                ReminderCard(
                    rem = rem,
                    onDone = { onDone(rem.id) },
                    onNextChoice = { onNextChoice(rem.id, it) },
                    onCustomNext = { onCustomNext(rem) },
                    onEdit = { onEdit(rem) },
                    onDelete = { onDelete(rem.id) },
                )
            }
        }

        if (tomorrow.isNotEmpty()) {
            item { SectionHeader("Tomorrow", tomorrow.size, accent = palette.accent) }
            items(tomorrow, key = { "rm-${it.id}" }) { rem ->
                ReminderCard(
                    rem = rem,
                    onDone = { onDone(rem.id) },
                    onNextChoice = { onNextChoice(rem.id, it) },
                    onCustomNext = { onCustomNext(rem) },
                    onEdit = { onEdit(rem) },
                    onDelete = { onDelete(rem.id) },
                )
            }
        }

        if (upcoming.isNotEmpty()) {
            item { SectionHeader("Upcoming", upcoming.size) }
            items(upcoming, key = { "ru-${it.id}" }) { rem ->
                ReminderCard(
                    rem = rem,
                    onDone = { onDone(rem.id) },
                    onNextChoice = { onNextChoice(rem.id, it) },
                    onCustomNext = { onCustomNext(rem) },
                    onEdit = { onEdit(rem) },
                    onDelete = { onDelete(rem.id) },
                )
            }
        }

        if (state.showFinishedReminders && state.completedReminders.isNotEmpty()) {
            item { SectionHeader("Done / Fired one-time", state.completedReminders.size, accent = palette.textMuted) }
            items(state.completedReminders, key = { "rf-${it.id}" }) { rem ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(12.dp),
                    color = palette.surface,
                    border = BorderStroke(1.dp, palette.cardBorder),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(rem.title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                        val stLabel = if (rem.status == AppConstants.REMINDER_STATUS_REMOVED) "Fired one-time" else "Done"
                        Text(
                            "${rem.category} · $stLabel · ${TimeUtil.formatFireAtShort(rem.lastFiredAt ?: rem.completedAt ?: rem.fireAt)}",
                            style = MaterialTheme.typography.bodySmall,
                            color = palette.textMuted,
                        )
                    }
                }
            }
        }
    }
}
