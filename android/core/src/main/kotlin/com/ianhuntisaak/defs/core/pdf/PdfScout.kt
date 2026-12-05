package com.ianhuntisaak.defs.core.pdf

import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.healJson
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.UsageAccumulator
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.prompts.pdfScout
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.PdfLimits
import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/** What the scout decided about one section; the wire fields it adds to the section the client sent. */
@Serializable
class SectionClassification(
    val contentType: String = "prose",
    val suggestedTags: List<String> = emptyList(),
    val worthExtracting: Boolean = false,
    val confidence: Double = 0.0,
    val relatedTo: List<String> = emptyList(),
)

/** The outcome of a scout. */
sealed interface ScoutOutcome {
    /** [sections] are the client's, each with its classification added; [usage] sums the call and its repair. */
    class Classified(val sections: List<JsonObject>, val usage: Usage) : ScoutOutcome

    /** The reply could not be read as a list of classifications; [reason] is for the user. */
    class Unreadable(val reason: String) : ScoutOutcome
}

private val replyJson = Json { ignoreUnknownKeys = true; coerceInputValues = true; encodeDefaults = true }

/**
 * Classifies a PDF's structural sections with one paid call, plus at most one JSON repair. The
 * sections stay the client's own objects (extra keys come back unchanged); the scout only adds a
 * [SectionClassification]. Matches the scout half of `routes/pdf.py`. Nothing here loops or retries.
 */
class PdfScout(private val ai: Ai, private val prompts: PromptBuilder, private val limits: PdfLimits) {
    suspend fun classify(sections: List<JsonObject>, language: LanguageDefinition): ScoutOutcome {
        val prompt = prompts.pdfScout(sections, language)
        // The reply grows with the section count; the minimum alone truncates at about 40 sections.
        val maxTokens = maxOf(limits.scoutMinOutputTokens, sections.size * limits.scoutOutputTokensPerSection)
        val reply = ai.jsonCompletion(prompt.system, prompt.user, maxOutputTokens = maxTokens)
        val usage = UsageAccumulator().apply { add(reply.usage) }
        val healed = parseModelJsonHealing(reply.text) { ai.healJson(it) }
        usage.add(healed.healUsage)

        val parsed = when (val json = healed.parsed) {
            is ModelJson.Malformed -> return ScoutOutcome.Unreadable(json.reason)
            is ModelJson.Valid -> json.value
        }
        val scouted = (if (parsed is JsonObject) parsed["sections"] else parsed) as? JsonArray
            ?: return ScoutOutcome.Unreadable("Scout response missing sections array")
        return ScoutOutcome.Classified(merge(sections, scouted), checkNotNull(usage.total()))
    }
}

/**
 * Each of [sections] with the classification the model gave its id. A section the reply left out
 * (it truncated) is unclassified prose, still listed so the user can see it; so is one whose entry
 * does not fit the types. A later entry for an id wins.
 */
internal fun merge(sections: List<JsonObject>, scouted: JsonArray): List<JsonObject> {
    val classified = scouted.mapNotNull(::classification).toMap()
    return sections.map { original ->
        val classification = classified[original.getValue("id").stringOrNull()] ?: SectionClassification()
        val added = replyJson.encodeToJsonElement(SectionClassification.serializer(), classification) as JsonObject
        JsonObject(original + added)
    }
}

private fun classification(entry: JsonElement): Pair<String, SectionClassification>? {
    val id = (entry as? JsonObject)?.get("id").stringOrNull()?.takeIf { it.isNotEmpty() } ?: return null
    return try {
        id to replyJson.decodeFromJsonElement(SectionClassification.serializer(), entry)
    } catch (_: SerializationException) {
        null
    }
}
