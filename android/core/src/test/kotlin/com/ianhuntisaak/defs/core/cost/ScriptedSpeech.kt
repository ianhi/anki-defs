package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.tts.GoogleVoice
import com.ianhuntisaak.defs.core.tts.SpeechRequest
import com.ianhuntisaak.defs.core.tts.providers.SpeechTransport

/**
 * A speech transport that answers from [reply] and records what reached it, with no network. Each
 * request is recorded before its reply is chosen, so a call nobody expected still shows up in
 * [requests]. The default reply is a short clip.
 */
class ScriptedSpeech(
    private val reply: suspend (SpeechRequest) -> ByteArray = { "clip".encodeToByteArray() },
) : SpeechTransport {
    val requests = mutableListOf<SpeechRequest>()
    var voiceRequests = 0
    var voices: List<GoogleVoice> = emptyList()

    override suspend fun synthesize(request: SpeechRequest, key: ApiKey): ByteArray {
        requests += request
        return reply(request)
    }

    override suspend fun googleVoices(key: ApiKey, locale: String?): List<GoogleVoice> {
        voiceRequests++
        return voices
    }
}
