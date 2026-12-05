package com.ianhuntisaak.defs.core.tts.providers

import com.ianhuntisaak.defs.core.ai.providers.OneShotHttp
import com.ianhuntisaak.defs.core.ai.providers.wireJson
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.tts.GoogleVoice
import com.ianhuntisaak.defs.core.tts.SpeechRequest
import com.ianhuntisaak.defs.core.tts.TtsProviderId
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.Base64

/**
 * The real speech transport: OpenRouter's `audio/speech` and Google Cloud Text-to-Speech, one HTTP
 * request per call through [OneShotHttp]. Matches `tts_providers/openrouter.py` and `google.py`.
 * The base URLs are replaceable for a local test server.
 */
class HttpSpeech(
    private val openRouterBase: String = OPENROUTER_BASE,
    private val googleBase: String = GOOGLE_BASE,
) : SpeechTransport {
    private val http = OneShotHttp()

    override suspend fun synthesize(request: SpeechRequest, key: ApiKey): ByteArray = when (request.provider) {
        TtsProviderId.OpenRouter -> openRouter(request, key)
        TtsProviderId.Google -> google(request, key)
        TtsProviderId.Mms, TtsProviderId.KurdishTts -> throw IllegalArgumentException("${request.provider} cannot synthesize here")
    }

    private suspend fun openRouter(request: SpeechRequest, key: ApiKey): ByteArray {
        val model = requireNotNull(request.model) { "an OpenRouter synthesis names its model" }
        val voice = request.voice?.takeIf { it in model.voices } ?: model.defaultVoice
        val body = wireJson.encodeToString(OpenRouterSpeechBody(model.id, request.text, voice))
        val call = Request.Builder()
            .url("$openRouterBase/audio/speech")
            .header("Authorization", "Bearer ${key.reveal()}")
            .post(body.toRequestBody(JSON))
            .build()
        val audio = http.send(call, OPENROUTER_TIMEOUT_SECONDS)
        require(audio.isNotEmpty()) { "OpenRouter TTS returned an empty audio body" }
        return audio
    }

    private suspend fun google(request: SpeechRequest, key: ApiKey): ByteArray {
        val body = GoogleSynthesizeBody(
            input = GoogleInput(request.text),
            voice = GoogleVoiceChoice(request.locale, request.voice),
            audioConfig = GoogleAudioConfig(),
        )
        val call = Request.Builder()
            .url("$googleBase/text:synthesize".toHttpUrl().newBuilder().addQueryParameter("key", key.reveal()).build())
            .post(wireJson.encodeToString(body).toRequestBody(JSON))
            .build()
        val reply = wireJson.decodeFromString<GoogleSynthesizeReply>(http.send(call, GOOGLE_TIMEOUT_SECONDS).decodeToString())
        return Base64.getDecoder().decode(reply.audioContent)
    }

    override suspend fun googleVoices(key: ApiKey, locale: String?): List<GoogleVoice> {
        val url = "$googleBase/voices".toHttpUrl().newBuilder().addQueryParameter("key", key.reveal())
        locale?.let { url.addQueryParameter("languageCode", it) }
        val reply = wireJson.decodeFromString<GoogleVoicesReply>(
            http.send(Request.Builder().url(url.build()).build(), GOOGLE_TIMEOUT_SECONDS).decodeToString(),
        )
        return reply.voices.mapNotNull { v -> v.name?.takeIf { it.isNotEmpty() }?.let { GoogleVoice(it, v.ssmlGender) } }
    }

    private companion object {
        const val OPENROUTER_BASE = "https://openrouter.ai/api/v1"
        const val GOOGLE_BASE = "https://texttospeech.googleapis.com/v1"
        const val OPENROUTER_TIMEOUT_SECONDS = 60
        const val GOOGLE_TIMEOUT_SECONDS = 30
        val JSON = "application/json".toMediaType()
    }
}

@Serializable
private class OpenRouterSpeechBody(
    val model: String,
    val input: String,
    val voice: String,
    @SerialName("response_format") val responseFormat: String = "mp3",
)

@Serializable
private class GoogleInput(val text: String)

@Serializable
private class GoogleVoiceChoice(val languageCode: String, val name: String? = null)

@Serializable
private class GoogleAudioConfig(val audioEncoding: String = "MP3", val sampleRateHertz: Int = 24000)

@Serializable
private class GoogleSynthesizeBody(val input: GoogleInput, val voice: GoogleVoiceChoice, val audioConfig: GoogleAudioConfig)

@Serializable
private class GoogleSynthesizeReply(val audioContent: String)

@Serializable
private class GoogleVoiceEntry(val name: String? = null, val ssmlGender: String? = null)

@Serializable
private class GoogleVoicesReply(val voices: List<GoogleVoiceEntry> = emptyList())
