package com.ianhuntisaak.defs.core.tts

/**
 * One selectable voice (`TtsVoice` in `shared/types.ts`): [category] is a coarse tier tag the
 * picker groups by, [gender] is `female`, `male`, `neutral` or null. [isDefault] is set only by a
 * provider that has a default voice.
 */
data class SpeechVoice(
    val id: String,
    val displayName: String,
    val gender: String?,
    val category: String,
    val isDefault: Boolean? = null,
)

// Tier prefixes in Google voice names; longer ones first so "Chirp3-HD" wins over "Chirp3".
private val VOICE_TIERS = listOf(
    "Chirp3-HD" to "Chirp3 HD",
    "Chirp-HD" to "Chirp HD",
    "Neural2" to "Neural2",
    "Studio" to "Studio",
    "Polyglot" to "Polyglot",
    "News" to "News",
    "Wavenet" to "WaveNet",
    "Standard" to "Standard",
)

private val KNOWN_GENDERS = setOf("female", "male", "neutral")

/** Google's [voice] as the voice picker lists it. Matches `GoogleTtsProvider.list_voices`. */
fun GoogleVoice.toSpeechVoice() = SpeechVoice(
    id = name,
    // The variant suffix (`Kore`, `B`) is the short label.
    displayName = name.substringAfterLast('-'),
    gender = ssmlGender?.lowercase()?.takeIf { it in KNOWN_GENDERS },
    category = VOICE_TIERS.firstOrNull { (prefix, _) -> "-$prefix-" in name }?.second ?: "Other",
)
