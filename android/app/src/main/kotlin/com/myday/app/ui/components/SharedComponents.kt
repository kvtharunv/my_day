package com.myday.app.ui.components

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.NotificationsActive
import androidx.compose.material.icons.outlined.Repeat
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Star
import androidx.compose.material.icons.outlined.WbSunny
import androidx.compose.material.icons.outlined.NightsStay
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.myday.app.domain.AppConstants
import com.myday.app.domain.BriefRecord
import com.myday.app.domain.ReminderRecord
import com.myday.app.domain.TaskOccurrence
import com.myday.app.domain.TimeUtil
import com.myday.app.ui.theme.MyDayColors

@Composable
fun SectionHeader(
    title: String,
    count: Int? = null,
    accent: Color = MyDayColors.current.text,
    trailing: @Composable (() -> Unit)? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(top = 12.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = if (count != null) "$title ($count)" else title,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Bold,
            color = accent,
            modifier = Modifier.weight(1f),
        )
        trailing?.invoke()
    }
}

@Composable
fun StatusBadge(
    text: String,
    containerColor: Color,
    contentColor: Color,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(containerColor)
            .padding(horizontal = 6.dp, vertical = 2.dp),
    ) {
        Text(
            text = text,
            fontSize = 11.sp,
            fontWeight = FontWeight.SemiBold,
            color = contentColor,
            maxLines = 1,
        )
    }
}

@Composable
fun QuickAddBar(
    value: String,
    onValueChange: (String) -> Unit,
    onSubmit: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val palette = MyDayColors.current
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        color = palette.surface,
        border = BorderStroke(1.dp, palette.cardBorder),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 12.dp, end = 6.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = value,
                onValueChange = onValueChange,
                placeholder = {
                    Text(
                        "Quick add: \"Call Ramesh tomorrow 11 AM\"",
                        fontSize = 13.sp,
                        color = palette.textMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                singleLine = true,
                modifier = Modifier.weight(1f),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = Color.Transparent,
                    unfocusedBorderColor = Color.Transparent,
                    focusedContainerColor = Color.Transparent,
                    unfocusedContainerColor = Color.Transparent,
                ),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { onSubmit() }),
            )
            Surface(
                modifier = Modifier
                    .clip(RoundedCornerShape(10.dp))
                    .clickable(onClick = onSubmit),
                color = palette.accent,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Add,
                    contentDescription = "Parse quick add",
                    tint = Color.White,
                    modifier = Modifier.padding(8.dp),
                )
            }
        }
    }
}

@Composable
fun BriefCard(
    brief: BriefRecord,
    modifier: Modifier = Modifier,
) {
    val palette = MyDayColors.current
    val isMorning = brief.kind == "morning"
    val bg = if (isMorning) palette.accentSoft else palette.violetSoft
    val tint = if (isMorning) palette.accent else palette.violet

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        color = bg,
        border = BorderStroke(1.dp, tint.copy(alpha = 0.25f)),
    ) {
        Row(
            modifier = Modifier.padding(12.dp),
            verticalAlignment = Alignment.Top,
        ) {
            Icon(
                imageVector = if (isMorning) Icons.Outlined.WbSunny else Icons.Outlined.NightsStay,
                contentDescription = null,
                tint = tint,
                modifier = Modifier
                    .padding(top = 2.dp)
                    .size(20.dp),
            )
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = brief.title,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.Bold,
                    color = tint,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = brief.body,
                    style = MaterialTheme.typography.bodySmall,
                    color = palette.text,
                    lineHeight = 18.sp,
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TaskCard(
    occ: TaskOccurrence,
    isOverdue: Boolean = false,
    onToggleDone: (Boolean) -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    onMoveToToday: (() -> Unit)? = null,
    onMoveToTomorrow: (() -> Unit)? = null,
    onSkip: (() -> Unit)? = null,
) {
    val palette = MyDayColors.current
    val context = LocalContext.current
    val task = occ.task
    var menuExpanded by remember { mutableStateOf(false) }

    val borderColor = when {
        isOverdue && occ.isOpen -> palette.danger.copy(alpha = 0.55f)
        task.important && occ.isOpen -> palette.warning.copy(alpha = 0.55f)
        else -> palette.cardBorder
    }

    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onEdit),
        shape = RoundedCornerShape(14.dp),
        color = palette.surface,
        border = BorderStroke(1.dp, borderColor),
    ) {
        Row(
            modifier = Modifier.padding(start = 4.dp, end = 4.dp, top = 8.dp, bottom = 8.dp),
            verticalAlignment = Alignment.Top,
        ) {
            Checkbox(
                checked = occ.isDone,
                onCheckedChange = onToggleDone,
                colors = CheckboxDefaults.colors(
                    checkedColor = palette.success,
                    uncheckedColor = if (isOverdue) palette.danger else palette.textMuted,
                ),
            )

            Column(
                modifier = Modifier
                    .weight(1f)
                    .padding(top = 6.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (task.important) {
                        Icon(
                            imageVector = Icons.Outlined.Star,
                            contentDescription = "Important",
                            tint = palette.warning,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                    }
                    Text(
                        text = task.title,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = if (occ.isDone) palette.textMuted else palette.text,
                        textDecoration = if (occ.isDone) TextDecoration.LineThrough else TextDecoration.None,
                        modifier = Modifier.weight(1f),
                    )
                }

                Spacer(Modifier.height(4.dp))

                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    if (isOverdue && occ.isOpen) {
                        StatusBadge("Overdue · ${TimeUtil.formatDateShort(occ.occurrenceDate)}", palette.dangerSoft, palette.danger)
                    }
                    if (task.startTime != null) {
                        StatusBadge(TimeUtil.formatTime12h(task.startTime), palette.accentSoft, palette.accent)
                    }
                    if (task.priority == AppConstants.PRIORITY_HIGH) {
                        StatusBadge("High", palette.dangerSoft, palette.danger)
                    } else if (task.priority == AppConstants.PRIORITY_LOW) {
                        StatusBadge("Low", palette.surfaceAlt, palette.textMuted)
                    }
                    if (task.repeatMode != AppConstants.REPEAT_ONCE) {
                        StatusBadge(AppConstants.repeatLabel(task.repeatMode), palette.violetSoft, palette.violet)
                    }
                    if (task.reminderMode != AppConstants.REMINDER_NONE || task.notifyAtTime || task.warn10mBefore) {
                        val remLabel = when {
                            task.reminderMode != AppConstants.REMINDER_NONE ->
                                AppConstants.reminderModeLabel(task.reminderMode, task.customMinutes)
                            task.warn10mBefore -> "10m warn"
                            else -> "Notify at start"
                        }
                        StatusBadge(remLabel, palette.reminderSoft, palette.reminder)
                    }
                    if (task.taskType != AppConstants.TYPE_TASK) {
                        StatusBadge(task.taskType, palette.surfaceAlt, palette.textMuted)
                    }
                }

                if (task.notes.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = task.notes,
                        style = MaterialTheme.typography.bodySmall,
                        color = palette.textMuted,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }

                if (task.callPerson.isNotBlank() || task.callPhone.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .clickable(enabled = task.callPhone.isNotBlank()) {
                                val tel = TimeUtil.sanitizeTel(task.callPhone)
                                if (tel.isNotBlank()) {
                                    context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$tel")))
                                }
                            }
                            .padding(vertical = 2.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Call,
                            contentDescription = "Call",
                            tint = palette.accent,
                            modifier = Modifier.size(14.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                        val label = listOf(task.callPerson, task.callPhone)
                            .filter { it.isNotBlank() }
                            .joinToString(" · ")
                        Text(
                            text = label,
                            style = MaterialTheme.typography.labelSmall,
                            color = palette.accent,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }

            Box {
                IconButton(onClick = { menuExpanded = true }) {
                    Icon(
                        imageVector = Icons.Outlined.MoreVert,
                        contentDescription = "Task actions",
                        tint = palette.textMuted,
                    )
                }
                DropdownMenu(expanded = menuExpanded, onDismissRequest = { menuExpanded = false }) {
                    DropdownMenuItem(
                        text = { Text("Edit") },
                        leadingIcon = { Icon(Icons.Outlined.Edit, null) },
                        onClick = { menuExpanded = false; onEdit() },
                    )
                    if (onMoveToToday != null) {
                        DropdownMenuItem(
                            text = { Text("Move to today") },
                            leadingIcon = { Icon(Icons.Outlined.CalendarToday, null) },
                            onClick = { menuExpanded = false; onMoveToToday() },
                        )
                    }
                    if (onMoveToTomorrow != null && task.repeatMode == AppConstants.REPEAT_ONCE) {
                        DropdownMenuItem(
                            text = { Text("Move to tomorrow") },
                            leadingIcon = { Icon(Icons.Outlined.Schedule, null) },
                            onClick = { menuExpanded = false; onMoveToTomorrow() },
                        )
                    }
                    if (onSkip != null && occ.isOpen) {
                        DropdownMenuItem(
                            text = { Text("Skip today") },
                            leadingIcon = { Icon(Icons.Outlined.Close, null) },
                            onClick = { menuExpanded = false; onSkip() },
                        )
                    }
                    DropdownMenuItem(
                        text = { Text("Delete", color = palette.danger) },
                        leadingIcon = { Icon(Icons.Outlined.Delete, null, tint = palette.danger) },
                        onClick = { menuExpanded = false; onDelete() },
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReminderCard(
    rem: ReminderRecord,
    isPastPending: Boolean = false,
    onDone: () -> Unit,
    onNextChoice: (String) -> Unit,
    onCustomNext: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
) {
    val palette = MyDayColors.current
    val context = LocalContext.current
    var menuExpanded by remember { mutableStateOf(false) }
    var nextMenuExpanded by remember { mutableStateOf(false) }
    val isWaitingChoice = rem.status == AppConstants.REMINDER_STATUS_WAITING_CHOICE

    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onEdit),
        shape = RoundedCornerShape(14.dp),
        color = if (isWaitingChoice) palette.warningSoft.copy(alpha = 0.45f) else palette.surface,
        border = BorderStroke(
            width = 1.dp,
            color = when {
                isWaitingChoice -> palette.warning
                isPastPending -> palette.danger.copy(alpha = 0.6f)
                else -> palette.reminderBorder.copy(alpha = 0.65f)
            },
        ),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Icon(
                    imageVector = Icons.Outlined.NotificationsActive,
                    contentDescription = null,
                    tint = if (isWaitingChoice) palette.warning else palette.reminder,
                    modifier = Modifier
                        .padding(top = 2.dp)
                        .size(20.dp),
                )
                Spacer(Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = rem.title,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = palette.text,
                    )
                    Spacer(Modifier.height(4.dp))
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        StatusBadge(rem.category, palette.reminderSoft, palette.reminder)
                        StatusBadge(
                            TimeUtil.formatFireAtShort(rem.fireAt),
                            if (isPastPending) palette.dangerSoft else palette.surfaceAlt,
                            if (isPastPending) palette.danger else palette.text,
                        )
                        if (isWaitingChoice) {
                            StatusBadge("Choose next", palette.warningSoft, palette.warning)
                        } else if (rem.behavior == AppConstants.REMINDER_BEHAVIOR_ASK_NEXT) {
                            StatusBadge("Ask next", palette.accentSoft, palette.accent)
                        }
                    }
                    if (rem.notes.isNotBlank()) {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            text = rem.notes,
                            style = MaterialTheme.typography.bodySmall,
                            color = palette.textMuted,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    if (rem.callPerson.isNotBlank() || rem.callPhone.isNotBlank()) {
                        Spacer(Modifier.height(4.dp))
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.clickable(enabled = rem.callPhone.isNotBlank()) {
                                val tel = TimeUtil.sanitizeTel(rem.callPhone)
                                if (tel.isNotBlank()) {
                                    context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$tel")))
                                }
                            },
                        ) {
                            Icon(Icons.Outlined.Call, null, tint = palette.reminder, modifier = Modifier.size(14.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(
                                text = listOf(rem.callPerson, rem.callPhone).filter { it.isNotBlank() }.joinToString(" · "),
                                style = MaterialTheme.typography.labelSmall,
                                color = palette.reminder,
                            )
                        }
                    }
                }
                Box {
                    IconButton(onClick = { menuExpanded = true }, modifier = Modifier.size(32.dp)) {
                        Icon(Icons.Outlined.MoreVert, "Reminder actions", tint = palette.textMuted)
                    }
                    DropdownMenu(expanded = menuExpanded, onDismissRequest = { menuExpanded = false }) {
                        DropdownMenuItem(
                            text = { Text("Edit") },
                            leadingIcon = { Icon(Icons.Outlined.Edit, null) },
                            onClick = { menuExpanded = false; onEdit() },
                        )
                        DropdownMenuItem(
                            text = { Text("Delete", color = palette.danger) },
                            leadingIcon = { Icon(Icons.Outlined.Delete, null, tint = palette.danger) },
                            onClick = { menuExpanded = false; onDelete() },
                        )
                    }
                }
            }

            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(
                    onClick = onDone,
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                ) {
                    Icon(Icons.Outlined.Check, null, modifier = Modifier.size(16.dp), tint = palette.success)
                    Spacer(Modifier.width(4.dp))
                    Text("Done", color = palette.success, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }

                Box {
                    TextButton(
                        onClick = { nextMenuExpanded = true },
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                    ) {
                        Icon(Icons.Outlined.Repeat, null, modifier = Modifier.size(16.dp), tint = palette.reminder)
                        Spacer(Modifier.width(4.dp))
                        Text("Reschedule", color = palette.reminder, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                    }
                    DropdownMenu(expanded = nextMenuExpanded, onDismissRequest = { nextMenuExpanded = false }) {
                        DropdownMenuItem(text = { Text("In 10 minutes") }, onClick = { nextMenuExpanded = false; onNextChoice("10m") })
                        DropdownMenuItem(text = { Text("In 1 hour") }, onClick = { nextMenuExpanded = false; onNextChoice("1h") })
                        if (isPastPending) {
                            DropdownMenuItem(text = { Text("Move to today") }, onClick = { nextMenuExpanded = false; onNextChoice("today") })
                        }
                        DropdownMenuItem(text = { Text("Move to tomorrow") }, onClick = { nextMenuExpanded = false; onNextChoice("tomorrow") })
                        DropdownMenuItem(text = { Text("Pick date & time…") }, onClick = { nextMenuExpanded = false; onCustomNext() })
                    }
                }

                if (isPastPending) {
                    TextButton(
                        onClick = { onNextChoice("today") },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Text("Do today", color = palette.accent, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                    }
                } else {
                    TextButton(
                        onClick = { onNextChoice("tomorrow") },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Text("Tomorrow", color = palette.textMuted, fontSize = 12.sp)
                    }
                }
            }
        }
    }
}
