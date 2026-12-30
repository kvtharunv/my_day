package com.myday.app.data

import android.content.Context
import com.myday.app.domain.AppSettings
import com.myday.app.domain.TimeUtil
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class SettingsStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val _settings = MutableStateFlow(readFromPrefs())
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    fun load(): AppSettings = readFromPrefs().also { _settings.value = it }

    fun save(updated: AppSettings): AppSettings {
        val normalized = updated.copy(
            themeMode = if (updated.themeMode in setOf("system", "light", "dark")) updated.themeMode else "system",
            morningBriefTime = TimeUtil.normalizeHhmm(updated.morningBriefTime, "08:00"),
            eveningBriefTime = TimeUtil.normalizeHhmm(updated.eveningBriefTime, "20:30"),
        )
        prefs.edit()
            .putBoolean(KEY_NOTIFICATIONS_ON, normalized.notificationsOn)
            .putString(KEY_THEME_MODE, normalized.themeMode)
            .putBoolean(KEY_MORNING_ON, normalized.morningBriefOn)
            .putString(KEY_MORNING_TIME, normalized.morningBriefTime)
            .putBoolean(KEY_EVENING_ON, normalized.eveningBriefOn)
            .putString(KEY_EVENING_TIME, normalized.eveningBriefTime)
            .apply()
        _settings.value = normalized
        return normalized
    }

    private fun readFromPrefs(): AppSettings = AppSettings(
        notificationsOn = prefs.getBoolean(KEY_NOTIFICATIONS_ON, true),
        themeMode = prefs.getString(KEY_THEME_MODE, "system") ?: "system",
        morningBriefOn = prefs.getBoolean(KEY_MORNING_ON, true),
        morningBriefTime = prefs.getString(KEY_MORNING_TIME, "08:00") ?: "08:00",
        eveningBriefOn = prefs.getBoolean(KEY_EVENING_ON, true),
        eveningBriefTime = prefs.getString(KEY_EVENING_TIME, "20:30") ?: "20:30",
    )

    companion object {
        private const val PREFS_NAME = "my_day_settings"
        private const val KEY_NOTIFICATIONS_ON = "notifications_on"
        private const val KEY_THEME_MODE = "theme_mode"
        private const val KEY_MORNING_ON = "morning_brief_on"
        private const val KEY_MORNING_TIME = "morning_brief_time"
        private const val KEY_EVENING_ON = "evening_brief_on"
        private const val KEY_EVENING_TIME = "evening_brief_time"
    }
}
