package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.anki.plainSentence
import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.fileLanguage
import com.ianhuntisaak.defs.core.text.trimSpace
import java.math.BigInteger
import java.security.MessageDigest

// The pure rules of the TTS dispatcher; matches `services/tts.py` (fixtures: `shared/conformance/tts/`).

private const val SEED_BYTES = 8

/**
 * The `languages` entry for [code]: the exact code, else its base code (`es-MX` falls back to
 * `es`); the first of several equal codes wins. Null for a missing or unknown code.
 */
fun List<LanguageConfig>.entryFor(code: String?): LanguageConfig? {
    if (code.isNullOrEmpty()) return null
    return listOf(code, code.substringBefore('-')).firstNotNullOfOrNull { wanted -> firstOrNull { it.code == wanted } }
}

/** The voice pool configured for [code]: its entry's voices that are not blank. Empty means the provider's default voice. */
fun List<LanguageConfig>.voicesFor(code: String?): List<String> =
    entryFor(code)?.tts?.voices.orEmpty().filter { it.trimSpace().isNotEmpty() }

/**
 * One voice of the pool by [seed], or null when the pool is empty: the first eight bytes of
 * SHA-256 of the seed's UTF-8 as a big-endian number, modulo the pool size. Deterministic, so every
 * audio field of a note shares one voice and a repeated request picks the same one.
 */
fun List<LanguageConfig>.pickVoice(code: String?, seed: String = ""): String? {
    val pool = voicesFor(code).ifEmpty { return null }
    val digest = MessageDigest.getInstance("SHA-256").digest(seed.encodeToByteArray())
    return pool[BigInteger(1, digest.copyOf(SEED_BYTES)).mod(BigInteger.valueOf(pool.size.toLong())).toInt()]
}

/** The voice a note gets, seeded by its first audio text (the word, or the cloze sentence). */
fun List<LanguageConfig>.noteVoice(code: String?, firstText: String): String? = pickVoice(code, spokenText(firstText))

/**
 * [text] as read aloud: cloze blanks filled in, `**bold**` markers dropped, trimmed. Every audio
 * request normalizes through this, so a vocabulary example and its cloze sentence share one clip.
 */
fun spokenText(text: String): String = text.plainSentence().trimSpace()

/**
 * The hyphen-form speech locale of [code]: the entry's override, else the language file's own,
 * else the code. Anki's `{{tts}}` tag derives from this.
 */
fun resolveLocale(languages: List<LanguageConfig>, files: Map<String, LanguageDefinition>, code: String): String =
    speechLocale(languages.entryFor(code)?.ttsLocale, files.fileLanguage(code)?.ttsLocale, code)

/** The locale from the [override] of a settings entry, the language file's [fileLocale] and the [code], in that order. */
fun speechLocale(override: String?, fileLocale: String?, code: String): String =
    (override?.ifEmpty { null } ?: fileLocale?.ifEmpty { null } ?: code).replace('_', '-')
