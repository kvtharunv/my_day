package com.myday.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

@Immutable
data class MyDayPalette(
    val bg: Color,
    val surface: Color,
    val surfaceAlt: Color,
    val cardBorder: Color,
    val text: Color,
    val textMuted: Color,
    val accent: Color,
    val accentSoft: Color,
    val violet: Color,
    val violetSoft: Color,
    val reminder: Color,
    val reminderSoft: Color,
    val reminderBorder: Color,
    val success: Color,
    val successSoft: Color,
    val warning: Color,
    val warningSoft: Color,
    val danger: Color,
    val dangerSoft: Color,
)

private val LightPalette = MyDayPalette(
    bg = Color(0xFFF5F7FC),
    surface = Color(0xFFFFFFFF),
    surfaceAlt = Color(0xFFEEF2FA),
    cardBorder = Color(0xFFDCE3F0),
    text = Color(0xFF171C2B),
    textMuted = Color(0xFF5A657D),
    accent = Color(0xFF4F5BD5),
    accentSoft = Color(0xFFE8EBFF),
    violet = Color(0xFF7C3AED),
    violetSoft = Color(0xFFF1E8FF),
    reminder = Color(0xFF0F766E),
    reminderSoft = Color(0xFFCCFBF1),
    reminderBorder = Color(0xFF14B8A6),
    success = Color(0xFF15803D),
    successSoft = Color(0xFFDCFCE7),
    warning = Color(0xFFB45309),
    warningSoft = Color(0xFFFEF3C7),
    danger = Color(0xFFB91C1C),
    dangerSoft = Color(0xFFFEE2E2),
)

private val DarkPalette = MyDayPalette(
    bg = Color(0xFF111520),
    surface = Color(0xFF192030),
    surfaceAlt = Color(0xFF222B40),
    cardBorder = Color(0xFF2E3A54),
    text = Color(0xFFEDF2FF),
    textMuted = Color(0xFF9AA7C2),
    accent = Color(0xFF6B78FF),
    accentSoft = Color(0xFF242C4E),
    violet = Color(0xFFA78BFA),
    violetSoft = Color(0xFF2D234B),
    reminder = Color(0xFF2DD4BF),
    reminderSoft = Color(0xFF133A37),
    reminderBorder = Color(0xFF2DD4BF),
    success = Color(0xFF4ADE80),
    successSoft = Color(0xFF163325),
    warning = Color(0xFFFBBF24),
    warningSoft = Color(0xFF3B2B14),
    danger = Color(0xFFF87171),
    dangerSoft = Color(0xFF3B1A1E),
)

val LocalMyDayPalette = staticCompositionLocalOf { LightPalette }

object MyDayColors {
    val current: MyDayPalette
        @Composable get() = LocalMyDayPalette.current
}

private val LightColorScheme = lightColorScheme(
    primary = LightPalette.accent,
    onPrimary = Color.White,
    primaryContainer = LightPalette.accentSoft,
    onPrimaryContainer = LightPalette.accent,
    secondary = LightPalette.reminder,
    onSecondary = Color.White,
    secondaryContainer = LightPalette.reminderSoft,
    onSecondaryContainer = LightPalette.reminder,
    tertiary = LightPalette.violet,
    tertiaryContainer = LightPalette.violetSoft,
    background = LightPalette.bg,
    onBackground = LightPalette.text,
    surface = LightPalette.surface,
    onSurface = LightPalette.text,
    surfaceVariant = LightPalette.surfaceAlt,
    onSurfaceVariant = LightPalette.textMuted,
    outline = LightPalette.cardBorder,
    error = LightPalette.danger,
    errorContainer = LightPalette.dangerSoft,
)

private val DarkColorScheme = darkColorScheme(
    primary = DarkPalette.accent,
    onPrimary = Color.White,
    primaryContainer = DarkPalette.accentSoft,
    onPrimaryContainer = DarkPalette.accent,
    secondary = DarkPalette.reminder,
    onSecondary = Color(0xFF0A2623),
    secondaryContainer = DarkPalette.reminderSoft,
    onSecondaryContainer = DarkPalette.reminder,
    tertiary = DarkPalette.violet,
    tertiaryContainer = DarkPalette.violetSoft,
    background = DarkPalette.bg,
    onBackground = DarkPalette.text,
    surface = DarkPalette.surface,
    onSurface = DarkPalette.text,
    surfaceVariant = DarkPalette.surfaceAlt,
    onSurfaceVariant = DarkPalette.textMuted,
    outline = DarkPalette.cardBorder,
    error = DarkPalette.danger,
    errorContainer = DarkPalette.dangerSoft,
)

@Composable
fun MyDayTheme(
    themeMode: String = "system",
    content: @Composable () -> Unit,
) {
    val useDark = when (themeMode) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }
    val palette = if (useDark) DarkPalette else LightPalette
    val colorScheme = if (useDark) DarkColorScheme else LightColorScheme

    CompositionLocalProvider(LocalMyDayPalette provides palette) {
        MaterialTheme(
            colorScheme = colorScheme,
            content = content,
        )
    }
}
