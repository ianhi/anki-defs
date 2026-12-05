package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/** A word read from a photo and its definition (empty when the photo gave none). */
data class ExtractedPair(val word: String, val definition: String)

/** What a vocabulary photo gave. The call is recorded either way. */
sealed interface PairsOutcome {
    data class Pairs(val pairs: List<ExtractedPair>, val usage: Usage) : PairsOutcome

    /** The reply was not JSON. A photo is one call, never repaired. */
    data object NotJson : PairsOutcome
}

private val ARTICLES = listOf("the ", "a ", "an ")

/**
 * One vision call that reads vocabulary pairs from [image], with [prompt]. A reply is an object with
 * `pairs`, a list, or one pair; an entry counts only with a non-blank string `word`, and its
 * definition is its string `definition` without surrounding whitespace and without one leading
 * English article. Never retried. Matches `ai.get_vision_extraction`.
 */
suspend fun Ai.extractPairs(prompt: PromptPair, image: ImageInput): PairsOutcome {
    val reply = visionCompletion(prompt.system, prompt.user, image, json = true)
    val parsed = (parseModelJson(reply.text) as? ModelJson.Valid)?.value ?: return PairsOutcome.NotJson
    val entries = when {
        parsed is JsonObject && "pairs" in parsed -> parsed["pairs"] as? JsonArray
        parsed is JsonArray -> parsed
        else -> JsonArray(listOf(parsed))
    }
    val pairs = entries.orEmpty().mapNotNull { entry ->
        val item = entry as? JsonObject ?: return@mapNotNull null
        val word = item["word"].stringOrNull()?.trimSpace()?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
        val definition = item["definition"].stringOrNull()?.trimSpace().orEmpty()
        val article = ARTICLES.firstOrNull { definition.startsWith(it, ignoreCase = true) }
        ExtractedPair(word, if (article == null) definition else definition.substring(article.length))
    }
    return PairsOutcome.Pairs(pairs, reply.usage)
}

/** A transcription: [text] without surrounding whitespace. */
data class Transcription(val text: String, val usage: Usage)

/** One vision call that transcribes a cloze exercise [image] with [prompt]. Never retried. Matches `ai.get_cloze_transcription`. */
suspend fun Ai.transcribeCloze(prompt: PromptPair, image: ImageInput): Transcription {
    val reply = visionCompletion(prompt.system, prompt.user, image, json = false)
    return Transcription(reply.text.trimSpace(), reply.usage)
}

/** What a cloze transcription gave. The calls are recorded either way. */
sealed interface ClozeOutcome {
    /** The exercises and the parts the model could not turn into one; [usage] covers the repair too. */
    data class Items(val items: List<JsonElement>, val unsupported: List<JsonElement>, val usage: Usage) : ClozeOutcome

    /** The reply was not JSON, even after the one repair. */
    data object NotJson : ClozeOutcome
}

/**
 * One call that turns a transcription into cloze items with [prompt]; a reply that is not JSON costs
 * one more call, the repair. The reply is a list of items or an object with `items` and `unsupported`
 * lists; anything else in it counts as none. Never retried. Matches the call of `routes/photo.cloze_extract`.
 */
suspend fun Ai.clozeItems(prompt: PromptPair): ClozeOutcome {
    val reply = jsonCompletion(prompt.system, prompt.user)
    val healed = parseModelJsonHealing(reply.text) { healJson(it) }
    val parsed = (healed.parsed as? ModelJson.Valid)?.value ?: return ClozeOutcome.NotJson
    val items = if (parsed is JsonArray) parsed else (parsed as? JsonObject)?.get("items") as? JsonArray
    val unsupported = (parsed as? JsonObject)?.get("unsupported") as? JsonArray
    return ClozeOutcome.Items(items.orEmpty(), unsupported.orEmpty(), healed.healUsage?.let { reply.usage + it } ?: reply.usage)
}

/** One page read from a photo: its [text] and the [title] the model gave it, if any. */
data class PageTranscription(val text: String, val title: String?, val usage: Usage)

private const val TITLE_PREFIX = "title:"

/**
 * One vision call that reads the page photo [image] with [prompt] under [plan]. The model may start
 * with a `Title: …` line, split off here and cleaned to at most [titleChars] code points. Never
 * retried. Matches `ai.transcribe_reader_page`.
 */
suspend fun Ai.transcribePage(prompt: PromptPair, image: ImageInput, plan: Plan, titleChars: Int): PageTranscription {
    val reply = visionCompletion(prompt.system, prompt.user, image, json = false, plan = plan)
    val (title, text) = splitTitleLine(reply.text, titleChars)
    return PageTranscription(text, title, reply.usage)
}

/** `(title, text)` of a transcription whose first line may be `Title: …`; the title is null without that line or when it is empty. */
internal fun splitTitleLine(reply: String, titleChars: Int): Pair<String?, String> {
    val trimmed = reply.trimSpace()
    val first = trimmed.substringBefore('\n')
    if (!first.startsWith(TITLE_PREFIX, ignoreCase = true)) return null to trimmed
    return cleanTitle(first.substring(TITLE_PREFIX.length), titleChars) to trimmed.substringAfter('\n', "").trimSpace()
}
