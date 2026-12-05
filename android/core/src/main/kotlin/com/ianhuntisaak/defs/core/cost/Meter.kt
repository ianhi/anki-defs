package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.serialName
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * What a paid call spends: AI completions or TTS synthesis. [wire] is the stored and sent form
 * (`usage_log.meter`, the breaker's notice and status); it equals the JSON name.
 */
@Serializable
enum class Meter {
    @SerialName("ai") Ai,
    @SerialName("tts") Tts,
    ;

    val wire: String get() = serialName()

    companion object {
        fun fromWire(value: String): Meter =
            entries.firstOrNull { it.wire == value } ?: throw IllegalArgumentException("unknown meter: $value")
    }
}
