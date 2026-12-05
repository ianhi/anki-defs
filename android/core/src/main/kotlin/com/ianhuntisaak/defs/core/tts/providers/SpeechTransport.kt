package com.ianhuntisaak.defs.core.tts.providers

import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.tts.GoogleVoice
import com.ianhuntisaak.defs.core.tts.SpeechRequest

/**
 * The transport to the speech providers. Only `Gateway` may use it (enforced), so every synthesis
 * is metered. Implementations never retry, follow up or send a second request on their own.
 */
interface SpeechTransport {
    /** Sends one synthesis request and returns the audio; throws `AiRequestException` when it fails. */
    suspend fun synthesize(request: SpeechRequest, key: ApiKey): ByteArray

    /** Google's voices for [locale] (all when null). Free metadata, not a synthesis. */
    suspend fun googleVoices(key: ApiKey, locale: String?): List<GoogleVoice>

    /** A transport for a gateway that never speaks (tests of other features): any use fails loudly. */
    object None : SpeechTransport {
        override suspend fun synthesize(request: SpeechRequest, key: ApiKey): ByteArray =
            error("unexpected speech call for ${request.provider}")

        override suspend fun googleVoices(key: ApiKey, locale: String?): List<GoogleVoice> = error("unexpected voice list call")
    }
}
