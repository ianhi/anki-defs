package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject

/** The result of translating a batch of sentences; the paid calls are recorded in every case. */
sealed interface TranslationOutcome {
    /** One translation per sentence, in order; a missing one is empty. */
    data class Translated(val translations: List<String>, val usage: Usage) : TranslationOutcome

    /** The reply was not JSON, even after the one repair. */
    data object MalformedJson : TranslationOutcome

    /** The reply was JSON without a `translations` list. */
    data object MissingTranslations : TranslationOutcome
}

/**
 * One paid call to translate [sentenceCount] sentences with [prompt]; malformed JSON costs at
 * most one more call (the repair). Never retried. Matches the call of `routes/translate`.
 */
suspend fun Ai.translatePassage(prompt: PromptPair, sentenceCount: Int): TranslationOutcome {
    val reply = jsonCompletion(prompt.system, prompt.user)
    val healed = parseModelJsonHealing(reply.text) { healJson(it) }
    val parsed = (healed.parsed as? ModelJson.Valid)?.value ?: return TranslationOutcome.MalformedJson
    val list = (parsed as? JsonObject)?.get("translations") as? JsonArray ?: return TranslationOutcome.MissingTranslations
    val translations = list.map { if (it is JsonNull) "" else it.stringOrNull() ?: it.toString() }
    // The client indexes by sentence, so the list is exactly as long as the input.
    val aligned = List(sentenceCount) { translations.getOrElse(it) { "" } }
    return TranslationOutcome.Translated(aligned, healed.healUsage?.let { reply.usage + it } ?: reply.usage)
}
