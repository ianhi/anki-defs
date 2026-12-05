package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.serialName
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** The TTS providers the settings UI knows (`TtsProviderId` in `shared/types.ts`). */
@Serializable
enum class TtsProviderId {
    @SerialName("google") Google,
    @SerialName("mms") Mms,
    @SerialName("kurdishtts") KurdishTts,
    @SerialName("openrouter") OpenRouter,
    ;

    val wire: String get() = serialName()

    companion object {
        fun fromWire(value: String): TtsProviderId? = entries.firstOrNull { it.wire == value }
    }
}
