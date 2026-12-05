package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog

/**
 * One synthesis, fully decided by the dispatcher: [text] (already as read aloud, within the length
 * cap), the BCP-47 [locale], the [voice] the note asked for (null for the model's default), and for
 * a provider with a model catalog (OpenRouter) that [model]; Google has none.
 */
class SpeechRequest(
    val provider: TtsProviderId,
    val text: String,
    val locale: String,
    val voice: String?,
    val model: TtsVoiceCatalog.Model?,
)

/** One entry of Google's voice list: its name and `ssmlGender` as the API reports them. */
data class GoogleVoice(val name: String, val ssmlGender: String?)
