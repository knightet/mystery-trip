package com.taetaeso.mysterytrip

import android.content.Context
import android.content.res.Configuration
import androidx.core.content.edit
import java.util.Locale

/** The languages the app speaks. Each goes by its own name, so that anyone finds theirs. */
enum class Language(val code: String, val ownName: String) {
    KOREAN("ko", "한국어"),
    ENGLISH("en", "English"),
    ;

    companion object {
        fun of(code: String?): Language? = entries.find { it.code == code }
    }
}

private const val SETTINGS = "settings"
private const val LANGUAGE = "language"

/** Kept on this phone. Until the traveller picks one, the app follows the language of the phone. */
var Context.chosenLanguage: Language?
    get() = Language.of(getSharedPreferences(SETTINGS, Context.MODE_PRIVATE).getString(LANGUAGE, null))
    set(language) = getSharedPreferences(SETTINGS, Context.MODE_PRIVATE).edit { putString(LANGUAGE, language?.code) }

/** This context with its texts in the chosen language. Everything else stays as the phone has it. */
fun Context.inChosenLanguage(): Context {
    val language = chosenLanguage ?: return this
    val only = Configuration().apply {
        fontScale = 0f // not set, so the text size of the phone stays
        setLocale(Locale.forLanguageTag(language.code))
    }
    return createConfigurationContext(only)
}
