package com.myday.app

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.myday.app.reminders.ReminderNotifications
import com.myday.app.ui.MyDayAppScreen
import com.myday.app.ui.MyDayViewModel
import com.myday.app.ui.theme.MyDayTheme

class MainActivity : ComponentActivity() {
    private val viewModel: MyDayViewModel by viewModels()
    private var notificationsPermitted by mutableStateOf(true)

    private val notifPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        notificationsPermitted = granted
        (application as MyDayApp).scheduler.rescheduleAll()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        notificationsPermitted = ReminderNotifications.canPostNotifications(this)
        handleIncomingIntent(intent)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !notificationsPermitted) {
            notifPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }

        setContent {
            val state by viewModel.state.collectAsState()
            MyDayTheme(themeMode = state.settings.themeMode) {
                MyDayAppScreen(
                    state = state,
                    viewModel = viewModel,
                    notificationsPermitted = notificationsPermitted,
                    onRequestNotificationPermission = {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                            notifPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                        }
                    },
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIncomingIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        notificationsPermitted = ReminderNotifications.canPostNotifications(this)
        viewModel.refreshAll()
    }

    private fun handleIncomingIntent(intent: Intent?) {
        val openTab = intent?.getStringExtra(ReminderNotifications.EXTRA_OPEN_TAB)
        if (!openTab.isNullOrBlank()) {
            viewModel.selectTabByName(openTab)
        }
    }
}
