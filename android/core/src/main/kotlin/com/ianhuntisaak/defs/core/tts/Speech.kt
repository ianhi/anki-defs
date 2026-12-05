package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.AudioClips
import com.ianhuntisaak.defs.core.anki.NoteAudio
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.TtsLimits
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.text.trimSpace
import java.security.MessageDigest

/** The text is longer than one clip may be; nothing was sent to a provider. */
class TextTooLong(chars: Int, max: Int) : IllegalArgumentException("text is $chars characters; the audio limit is $max")

/** A clip: the card-media [filename] it is stored under and its [audio] bytes. */
class Clip(val filename: String, val audio: ByteArray) {
    val contentType: String get() = if (filename.endsWith(".wav")) "audio/wav" else "audio/mpeg"
}

/** The answer of the availability check: usable, or why not. */
sealed interface Availability {
    /** [voiceCount] is set by a provider whose probe lists voices. */
    data class Yes(val voiceCount: Int? = null) : Availability

    data class No(val error: String) : Availability
}

private const val CLIP_EXTENSION = "mp3"

/**
 * The deterministic card-media name of a clip: the hash covers provider, voice, locale and text, so
 * a different voice or provider is a different file and the same clip is the same file everywhere.
 * Matches `tts_providers.audio_filename`.
 */
fun audioFilename(provider: TtsProviderId, voice: String?, locale: String, text: String): String {
    val digest = MessageDigest.getInstance("MD5").digest("${provider.wire}|${voice.orEmpty()}|$locale|$text".encodeToByteArray())
    return "anki-defs-${digest.joinToString("") { "%02x".format(it) }}.$CLIP_EXTENSION"
}

/**
 * The TTS dispatcher: the one entry point for synthesis and the free provider checks. Every
 * decision (which provider, which voice, which locale, the length cap) comes from the language's
 * settings entry; a synthesis is made at most once per clip: it goes through
 * `Gateway.synthesizeSpeech` on a cache miss, and a failure is never retried here. Matches
 * `services/tts.py`.
 */
class Speech(
    private val gateway: Gateway,
    private val settings: suspend () -> Settings,
    private val providers: TtsProviders,
    private val files: Map<String, LanguageDefinition>,
    private val languages: LanguageResolver,
    private val cache: SpeechCache,
    private val limits: TtsLimits,
) : AudioClips {
    private val inFlight = KeyedMutex()

    val providerList: List<TtsProviderInfo> get() = providers.all

    /** The provider that speaks [code] under [settings], or null for the browser voice. */
    fun providerFor(settings: Settings, code: String?): TtsProviderId? = providers.select(settings.speech, code)

    /** What TTS will do per language, for the settings summary. */
    fun effective(settings: Settings): Map<String, EffectiveProvider> = providers.effective(settings.speech, files)

    /**
     * Audio for one text, from the cache or, on a miss, one paid synthesis. The filename is the
     * card-media name, so a clip previewed in chat is reused when the card is added. Text over the
     * length cap is [TextTooLong] before any provider call. Callers asking for one clip at once
     * share a single synthesis: the second waits, then finds the file.
     */
    suspend fun synthesizeCached(provider: TtsProviderId, text: String, locale: String, current: Settings, voice: String?): Clip {
        val size = text.codePointLength()
        if (size > limits.maxSpeakChars) throw TextTooLong(size, limits.maxSpeakChars)
        val filename = audioFilename(provider, voice, locale, text)
        return inFlight.withLock(filename) {
            cache.read(filename)?.let { return@withLock Clip(filename, it) }
            val model = if (provider == TtsProviderId.OpenRouter) {
                providers.openRouterModel(providers.configuredOpenRouterModel(current.ttsProviderConfig))
                    ?: throw IllegalArgumentException("Unknown OpenRouter TTS model: '${providers.configuredOpenRouterModel(current.ttsProviderConfig)}'")
            } else {
                null
            }
            val audio = gateway.synthesizeSpeech(SpeechRequest(provider, text, locale, voice, model))
            cache.write(filename, audio)
            Clip(filename, audio)
        }
    }

    /**
     * The clip for a speak request (the chat speaker and the Settings voice preview): [text] as
     * read aloud, in [languageCode]'s voice. [seedText] picks the note's voice (default: the text);
     * an explicit [voice] must be one the configured model offers. Refusals are 400s before any
     * paid call: the client falls back to the browser voice.
     */
    suspend fun speak(text: String, languageCode: String, seedText: String?, voice: String?): Clip {
        val current = settings()
        val spoken = spokenText(text)
        val language = languages.known(languageCode, current.languageSettings)
        if (spoken.isEmpty() || spoken.codePointLength() > limits.maxSpeakChars || language == null) {
            throw ClientError(400, "text and a known language are required")
        }
        val provider = providerFor(current, language.code)
        if (!current.ttsEnabled || provider == null) throw ClientError(400, "No TTS provider is enabled for this language")
        val chosen = voice?.ifEmpty { null }
        val voiceToUse = if (chosen != null) {
            val allowed = providers.allowedVoices(provider, current.ttsProviderConfig)
            if (allowed != null && chosen !in allowed) throw ClientError(400, "Voice '$chosen' is not offered by the configured model")
            chosen
        } else {
            current.languages.noteVoice(language.code, seedText?.ifEmpty { null } ?: spoken)
        }
        return synthesizeCached(provider, spoken, resolveLocale(current.languages, files, language.code), current, voiceToUse)
    }

    /**
     * Whether TTS can work for [providerWire] (a provider id) or, without one, for [languageCode]'s own
     * provider. Never a paid probe: OpenRouter's check is whether its key exists; Google's lists voices, which is free.
     */
    suspend fun check(providerWire: String?, languageCode: String?): Availability {
        val current = settings()
        val wire = providerWire?.ifEmpty { null }
        val id = if (wire != null) {
            providers.parse(wire) ?: return Availability.No("Unknown TTS provider: '$wire'")
        } else {
            providerFor(current, languageCode) ?: return Availability.No(
                "No TTS provider configured" + if (languageCode.isNullOrEmpty()) "" else " for language '$languageCode'",
            )
        }
        return when (id) {
            TtsProviderId.OpenRouter ->
                if (current.openRouterApiKey.isEmpty()) Availability.No("No OpenRouter API key configured") else Availability.Yes()
            TtsProviderId.Google -> googleAvailability()
            TtsProviderId.Mms, TtsProviderId.KurdishTts -> Availability.No("${providers[id].displayName} provider is not yet implemented.")
        }
    }

    private suspend fun googleAvailability(): Availability = try {
        Availability.Yes(gateway.googleVoices(null).size)
    } catch (_: MissingApiKeyError) {
        Availability.No("No Google Cloud TTS API key configured")
    } catch (e: AiRequestException) {
        Availability.No(e.userMessage())
    }

    /**
     * The voices [providerWire] offers for [locale], for the voice picker; empty for an unknown provider or one
     * with no list. [model] lists a not-yet-saved OpenRouter model's voices instead of the configured one
     * (an unknown model is an [IllegalArgumentException]).
     */
    suspend fun voices(providerWire: String, locale: String, model: String?): List<SpeechVoice> {
        val current = settings()
        return when (providers.parse(providerWire)) {
            TtsProviderId.OpenRouter -> openRouterVoices(current, model)
            TtsProviderId.Google -> try {
                gateway.googleVoices(locale).map { it.toSpeechVoice() }
            } catch (_: MissingApiKeyError) {
                emptyList()
            } catch (_: AiRequestException) {
                // A failed lookup is an empty list; the picker falls back to a text field.
                emptyList()
            }
            TtsProviderId.Mms, TtsProviderId.KurdishTts, null -> emptyList()
        }
    }

    private fun openRouterVoices(current: Settings, draftModel: String?): List<SpeechVoice> {
        val model = if (draftModel != null) {
            providers.openRouterModel(draftModel) ?: throw IllegalArgumentException("Unknown OpenRouter TTS model: '$draftModel'")
        } else {
            providers.openRouterModel(providers.configuredOpenRouterModel(current.ttsProviderConfig))
                ?: throw IllegalArgumentException("Unknown OpenRouter TTS model: '${providers.configuredOpenRouterModel(current.ttsProviderConfig)}'")
        }
        return model.voices.map { SpeechVoice(it, it, null, model.name, isDefault = it == model.defaultVoice) }
    }

    /**
     * The audio of one note's card: its first text seeds one voice that every later fragment
     * reuses. Best effort: a text that cannot be spoken (too long, no provider, a provider failure,
     * storage refusing the file) gives no clip and the card is still created; a tripped breaker is
     * not swallowed. Each fragment is one synthesis at most, none retried.
     */
    override fun forNote(
        settings: Settings,
        language: LanguageDefinition,
        ttsLocale: String,
        saveMedia: (filename: String, data: ByteArray) -> String,
    ): NoteAudio {
        val provider = providerFor(settings, language.code) ?: return NoteAudio { null }
        var voice: String? = null
        var voiceChosen = false
        return NoteAudio { text ->
            if (text.trimSpace().isEmpty()) return@NoteAudio null
            if (!voiceChosen) {
                voice = settings.languages.noteVoice(language.code, text)
                voiceChosen = true
            }
            val spoken = spokenText(text).ifEmpty { return@NoteAudio null }
            try {
                val clip = synthesizeCached(provider, spoken, ttsLocale, settings, voice)
                "[sound:${saveMedia(clip.filename, clip.audio)}]"
            } catch (_: IllegalArgumentException) {
                null
            } catch (_: AiRequestException) {
                null
            } catch (_: MissingApiKeyError) {
                null
            } catch (_: AnkiUnavailable) {
                null
            }
        }
    }
}
