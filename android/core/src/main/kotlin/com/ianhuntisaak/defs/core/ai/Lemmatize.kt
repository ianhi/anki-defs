package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.LemmaForm
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

/**
 * What one lemmatize call found. [lemmas] maps every input surface to its dictionary form (a
 * surface the model left out, or gave an empty lemma, is its own); [names] are the input surfaces
 * the model flagged as proper names; [usage] sums the call and its repair, if one was made.
 */
data class LemmatizedBatch(val lemmas: Map<String, String>, val names: Set<String>, val usage: Usage)

/**
 * The model's lemmatize reply was not the expected JSON object, even after the one repair. The
 * caller stores nothing from it: taking every word as its own lemma would poison the language's
 * lemma cache for good.
 */
class MalformedLemmaReply(message: String) : Exception(message)

/**
 * Lemmatizes [forms] with [prompt] (built for them by `PromptBuilder.lemmatizeBatch`): one paid
 * call, plus at most one repair of a malformed reply, both under [plan] when one is given. Never
 * retried. Matches `ai.lemmatize_batch` and `ai.parse_names`.
 */
suspend fun Ai.lemmatizeBatch(prompt: PromptPair, forms: List<LemmaForm>, plan: Plan? = null): LemmatizedBatch {
    val reply = jsonCompletion(prompt.system, prompt.user, plan = plan)
    val healed = parseModelJsonHealing(reply.text) { healJson(it, plan) }
    val usage = healed.healUsage?.let { reply.usage + it } ?: reply.usage
    val parsed = (healed.parsed as? ModelJson.Valid)?.value
        ?: throw MalformedLemmaReply("lemmatization response was not valid JSON")
    val listed = (parsed as? JsonObject)?.get("lemmas") as? JsonObject
        ?: throw MalformedLemmaReply("lemmatization response had no 'lemmas' object")

    val lemmas = forms.map { it.surface }.filter { it.isNotEmpty() }.associateWith { surface ->
        listed[surface].stringOrNull()?.takeIf { it.isNotEmpty() } ?: surface
    }
    val flagged = (parsed["names"] as? JsonArray).orEmpty().mapNotNull { it.stringOrNull() }
    return LemmatizedBatch(lemmas, flagged.filterTo(mutableSetOf()) { it in lemmas }, usage)
}
