package ai.equal.companion.voice

import ai.equal.companion.data.Api
import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import java.io.File
import java.util.Locale

/** Speaks replies: Sarvam Bulbul (natural Indic voice) via the backend, falling back to on-device TextToSpeech. */
class Speaker(private val context: Context, private val api: Api) {
    private var player: MediaPlayer? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false

    init {
        tts = TextToSpeech(context) { status -> ttsReady = status == TextToSpeech.SUCCESS }
    }

    suspend fun speak(text: String, language: String) {
        stop()
        try {
            val wav = api.speak(text, language)
            val f = File(context.cacheDir, "reply.wav").apply { writeBytes(wav) }
            player = MediaPlayer().apply {
                setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                setDataSource(f.absolutePath)
                prepare()
                start()
            }
        } catch (e: Exception) {
            speakOnDevice(text, language)
        }
    }

    private fun speakOnDevice(text: String, language: String) {
        val t = tts ?: return
        if (!ttsReady) return
        val loc = Locale.forLanguageTag(language)
        if (t.isLanguageAvailable(loc) >= TextToSpeech.LANG_AVAILABLE) t.language = loc
        t.speak(text, TextToSpeech.QUEUE_FLUSH, null, "reply")
    }

    fun stop() {
        player?.runCatching { stop(); release() }
        player = null
        tts?.stop()
    }

    fun shutdown() {
        stop()
        tts?.shutdown()
    }
}
