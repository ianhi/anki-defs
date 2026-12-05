package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.TranslationOutcome
import com.ianhuntisaak.defs.core.ai.translatePassage
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.tooLarge
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray

@Serializable
private class TranslatePassageResponse(val translations: List<String>, val usage: TokenUsage)

/** The status of a failed provider call, a reply that is not JSON or one without the list. */
private const val BAD_GATEWAY = 502

/**
 * Batched natural-English translation of Reader sentences. Matches `routes/translate.py`. One paid
 * call per request, plus at most one JSON repair; nothing retries. Bad input is a 400 before any call.
 */
fun Route.translateRoutes(backend: Backend) {
    val limits = backend.shared.limits.input

    post("/api/translate/passage") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val listed = (body["sentences"] as? JsonArray)?.map { it.stringOrNull() }
        if (listed.isNullOrEmpty() || listed.any { it == null }) {
            throw ClientError(400, "sentences must be a non-empty list of strings")
        }
        val sentences = listed.filterNotNull()
        if (sentences.size > limits.translateSentences) {
            throw ClientError(400, "too many sentences (got ${sentences.size}, max ${limits.translateSentences})")
        }
        val passage = body["passage"].stringOrNull().orEmpty()
        val size = passage.codePointLength() + sentences.sumOf { it.codePointLength() }
        if (size > limits.translateChars) throw tooLarge("passage and sentences", size, limits.translateChars)

        val language = backend.languages.knownOrPrimary(body["language"].stringOrNull(), backend.settings.settings().languageSettings)
        val prompt = backend.prompts.translatePassage(sentences, passage.ifEmpty { sentences.joinToString("\n") }, language)
        when (val outcome = aiCall(BAD_GATEWAY) { backend.ai.translatePassage(prompt, sentences.size) }) {
            is TranslationOutcome.Translated -> call.respondJson(TranslatePassageResponse(outcome.translations, TokenUsage.of(outcome.usage)))
            TranslationOutcome.MalformedJson -> throw ClientError(BAD_GATEWAY, "AI returned malformed JSON")
            TranslationOutcome.MissingTranslations -> throw ClientError(BAD_GATEWAY, "AI response missing translations list")
        }
    }
}
