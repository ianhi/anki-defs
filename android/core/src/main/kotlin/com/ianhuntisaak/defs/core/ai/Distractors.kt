package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJson
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.PyStr
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** Wrong answers a multiple-choice card needs. */
const val DISTRACTOR_COUNT = 3

/** One wrong answer: a word and its definition. Wire shape of `POST /api/chat/distractors`. */
@Serializable
data class Distractor(val word: String, val definition: String)

/** The result of asking for distractors. */
sealed interface DistractorOutcome {
    /** Exactly [DISTRACTOR_COUNT] distinct, non-blank distractors. */
    data class Ready(val distractors: List<Distractor>) : DistractorOutcome

    /** The reply cannot make a card; [reason] is for the user. */
    data class Unusable(val reason: String) : DistractorOutcome
}

/**
 * One paid call for distractors of [word] with [prompt]. Never retried. Matches
 * `ai.generate_distractors`, which raises where this returns [DistractorOutcome.Unusable].
 */
suspend fun Ai.distractors(prompt: PromptPair, word: String): DistractorOutcome =
    when (val parsed = parseModelJson(jsonCompletion(prompt.system, prompt.user).text)) {
        is ModelJson.Malformed -> DistractorOutcome.Unusable("Failed to parse AI response as JSON")
        is ModelJson.Valid -> usableDistractors(parsed.value, word)
    }

/** The first [DISTRACTOR_COUNT] usable items of the reply: not blank, not repeated, not [word] itself. */
internal fun usableDistractors(reply: JsonElement, word: String): DistractorOutcome {
    val items = ((reply as? JsonObject)?.get("distractors") as? JsonArray).orEmpty()
    val seen = mutableSetOf(PyStr.casefold(PyStr.strip(word)))
    val usable = items.mapNotNull { item ->
        val fields = item as? JsonObject ?: return@mapNotNull null
        val candidate = Distractor(fields.text("word"), fields.text("definition"))
        candidate.takeIf { it.word.isNotEmpty() && it.definition.isNotEmpty() && seen.add(PyStr.casefold(it.word)) }
    }
    if (usable.size < DISTRACTOR_COUNT) {
        return DistractorOutcome.Unusable("The model returned ${usable.size} usable distractors, $DISTRACTOR_COUNT are needed. Try again.")
    }
    return DistractorOutcome.Ready(usable.take(DISTRACTOR_COUNT))
}

private fun JsonObject.text(key: String): String =
    PyStr.strip((this[key] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty())
