package com.myday.app

import android.app.Application
import com.myday.app.data.MyDayDatabase
import com.myday.app.data.SettingsStore
import com.myday.app.reminders.ReminderNotifications
import com.myday.app.reminders.ReminderScheduler

class MyDayApp : Application() {
    lateinit var database: MyDayDatabase
        private set
    lateinit var settingsStore: SettingsStore
        private set
    lateinit var scheduler: ReminderScheduler
        private set

    override fun onCreate() {
        super.onCreate()
        database = MyDayDatabase(this)
        settingsStore = SettingsStore(this)
        scheduler = ReminderScheduler(this, database, settingsStore)
        ReminderNotifications.ensureChannels(this)
        scheduler.rescheduleAll()
    }
}
