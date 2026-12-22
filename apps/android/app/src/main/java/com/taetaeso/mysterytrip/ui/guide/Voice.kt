package com.taetaeso.mysterytrip.ui.guide

import android.content.Context
import android.media.AudioAttributes
import android.speech.tts.TextToSpeech
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import java.util.Locale

/** Reads the directions out with the voice of the phone. A phone without one for this language stays silent. */
class Voice(context: Context, private val language: Locale) {
    private var ready = false
    private var waiting: String? = null
    private val speech: TextToSpeech = TextToSpeech(context.applicationContext, ::started)

    private fun started(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        ready = speech.setLanguage(language) >= TextToSpeech.LANG_AVAILABLE
        speech.setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build(),
        )
        waiting?.let(::say)
    }

    /** The latest words count: whatever is still being said is out of date. */
    fun say(words: String) {
        if (ready) speech.speak(words, TextToSpeech.QUEUE_FLUSH, null, "guide") else waiting = words
    }

    fun hush() {
        waiting = null
        speech.stop()
    }

    fun close() = speech.shutdown()
}

@Composable
fun rememberVoice(): Voice {
    val context = LocalContext.current
    val language = screenLanguage()
    val voice = remember(language) { Voice(context, Locale.forLanguageTag(language)) }
    DisposableEffect(voice) { onDispose(voice::close) }
    return voice
}
