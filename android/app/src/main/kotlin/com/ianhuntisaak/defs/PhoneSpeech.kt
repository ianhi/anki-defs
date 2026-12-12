package com.ianhuntisaak.defs

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.util.Locale
import org.json.JSONException
import org.json.JSONObject

/**
 * The phone's own text-to-speech for the page (free, on the device). A WebView has no
 * `speechSynthesis`, so the page talks to this through a message listener that Android injects
 * only into our own origin (`shared/data/android-host.json` names it).
 *
 * The page sends `{"op":"speak","id":"…","text":"…","lang":"bn-IN"}` or `{"op":"stop"}`; each
 * speak is answered once with `{"id":"…","event":"ended"|"interrupted"|"error","message"?}`.
 * A newer speak interrupts the one playing. Every call is on the main thread.
 */
class PhoneSpeech(context: Context) : WebViewCompat.WebMessageListener {
    private val main = Handler(Looper.getMainLooper())
    private var engineState = EngineState.Starting
    private val tts = TextToSpeech(context.applicationContext) { status ->
        main.post { engineReady(status == TextToSpeech.SUCCESS) }
    }

    /** The page's reply channel; the latest page that spoke (one WebView, one page). */
    private var reply: JavaScriptReplyProxy? = null

    /** The utterance speaking or waiting for the engine; answered exactly once. */
    private var current: Utterance? = null

    private data class Utterance(val id: String, val text: String, val language: String)

    private enum class EngineState { Starting, Ready, Failed }

    init {
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            // Called on the engine's thread; every answer is made on the main thread.
            override fun onStart(utteranceId: String) = Unit

            override fun onDone(utteranceId: String) {
                main.post { finish(utteranceId, "ended") }
            }

            override fun onStop(utteranceId: String, interrupted: Boolean) {
                main.post { finish(utteranceId, "interrupted") }
            }

            @Deprecated("Superseded by onError(String, Int)")
            override fun onError(utteranceId: String) {
                main.post { finish(utteranceId, "error", "The phone voice failed.") }
            }

            override fun onError(utteranceId: String, errorCode: Int) {
                main.post { finish(utteranceId, "error", errorText(errorCode)) }
            }
        })
    }

    /** Listens on [view] for our own origin only; false if this WebView cannot (it then has no phone voice). */
    fun attach(view: WebView, bridgeName: String): Boolean {
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(view, bridgeName, setOf(DefsApp.ORIGIN), this)
            return true
        }
        Log.w(DefsApp.TAG, "WebView has no message listener: no phone voice")
        return false
    }

    override fun onPostMessage(view: WebView, message: WebMessageCompat, sourceOrigin: Uri, isMainFrame: Boolean, replyProxy: JavaScriptReplyProxy) {
        if (!isMainFrame) return
        val request = try {
            JSONObject(message.data ?: return)
        } catch (e: JSONException) {
            Log.w(DefsApp.TAG, "Unreadable speech message", e)
            return
        }
        reply = replyProxy
        when (request.optString("op")) {
            "speak" -> speak(Utterance(request.optString("id"), request.optString("text"), request.optString("lang")))
            "stop" -> stop()
        }
    }

    fun shutdown() {
        current?.let { send(it.id, "interrupted") }
        current = null
        reply = null
        tts.shutdown()
    }

    private fun speak(utterance: Utterance) {
        current?.let { send(it.id, "interrupted") }
        current = utterance
        when (engineState) {
            EngineState.Starting -> Unit // spoken by engineReady
            EngineState.Ready -> start(utterance)
            EngineState.Failed -> finish(utterance.id, "error", "This phone has no text-to-speech engine.")
        }
    }

    private fun stop() {
        val utterance = current ?: return
        current = null
        tts.stop()
        send(utterance.id, "interrupted")
    }

    private fun engineReady(ok: Boolean) {
        engineState = if (ok) EngineState.Ready else EngineState.Failed
        if (!ok) Log.w(DefsApp.TAG, "Text-to-speech engine did not start")
        val waiting = current ?: return
        if (ok) start(waiting) else finish(waiting.id, "error", "This phone has no text-to-speech engine.")
    }

    private fun start(utterance: Utterance) {
        val locale = Locale.forLanguageTag(utterance.language)
        val missing = when (tts.setLanguage(locale)) {
            TextToSpeech.LANG_MISSING_DATA, TextToSpeech.LANG_NOT_SUPPORTED -> true
            else -> false
        }
        if (missing) {
            finish(utterance.id, "error", "No phone voice for ${locale.getDisplayLanguage(Locale.US)}: add one in Android's text-to-speech settings.")
            return
        }
        if (utterance.text.length > TextToSpeech.getMaxSpeechInputLength()) {
            finish(utterance.id, "error", "This text is too long for the phone voice.")
            return
        }
        if (tts.speak(utterance.text, TextToSpeech.QUEUE_FLUSH, null, utterance.id) != TextToSpeech.SUCCESS) {
            finish(utterance.id, "error", "The phone voice could not start.")
        }
    }

    /** Answers [id] if it is still the current utterance; a late callback for an older one is dropped. */
    private fun finish(id: String, event: String, message: String? = null) {
        if (current?.id != id) return
        current = null
        if (message != null) Log.w(DefsApp.TAG, "Phone voice: $message")
        send(id, event, message)
    }

    // A reply proxy exists only once attach found WEB_MESSAGE_LISTENER and a message arrived.
    @SuppressLint("RequiresFeature")
    private fun send(id: String, event: String, message: String? = null) {
        val body = JSONObject().put("id", id).put("event", event)
        if (message != null) body.put("message", message)
        reply?.postMessage(body.toString())
    }

    private fun errorText(code: Int): String = when (code) {
        TextToSpeech.ERROR_NOT_INSTALLED_YET -> "The phone voice is still downloading. Try again in a minute."
        TextToSpeech.ERROR_NETWORK, TextToSpeech.ERROR_NETWORK_TIMEOUT -> "The phone voice needs the network for this language."
        else -> "The phone voice failed (code $code)."
    }
}
