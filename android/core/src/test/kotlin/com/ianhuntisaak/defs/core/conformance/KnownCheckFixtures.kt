package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.reader.KnownMatch
import com.ianhuntisaak.defs.core.reader.Matcher
import com.ianhuntisaak.defs.core.reader.StoryNewWord
import com.ianhuntisaak.defs.core.reader.classify
import com.ianhuntisaak.defs.core.reader.newWords
import com.ianhuntisaak.defs.core.reader.graphemeCount
import com.ianhuntisaak.defs.core.reader.usableSuffixes
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Fixture adapters for `known_check.*` and `lemma_index.language_code`. */
object KnownCheckFixtures {
    fun functions(files: () -> Map<String, LanguageDefinition>): Map<String, (JsonElement) -> JsonElement> = mapOf(
        "known_check.grapheme_count" to { i -> JsonPrimitive(graphemeCount(i.text("text"))) },
        "known_check.language_suffixes" to { i ->
            val language = i.jsonObject["language"] as? JsonObject
            val key = i.jsonObject["key"]?.jsonPrimitive?.content ?: "knownSuffixes"
            val listed = (language?.get(key) as? JsonArray)?.mapNotNull { it.jsonPrimitive.takeIf(JsonPrimitive::isString)?.content }
            JsonArray(usableSuffixes(listed).map(::JsonPrimitive))
        },
        "known_check.Matcher.match" to { i ->
            val o = i.jsonObject
            val matcher = if ("language" in o) {
                Matcher(o.texts("studied"), files().getValue(i.text("language")))
            } else {
                Matcher(o.texts("studied"), o.texts("suffixes"), o.texts("derivedSuffixes"))
            }
            JsonObject(
                mapOf(
                    "suffixOrder" to JsonArray(matcher.suffixOrder.map(::JsonPrimitive)),
                    "matches" to JsonArray(o.texts("tokens").map { token -> matcher.match(token)?.let(::matchJson) ?: JsonNull }),
                ),
            )
        },
        "known_check.classify" to { i ->
            val o = i.jsonObject
            val lemmas = o.strings("lemmas")
            val names = o.texts("names").toSet()
            val result = classify(
                o.texts("surfaces"),
                Matcher(o.texts("studied"), o.texts("suffixes"), o.texts("derivedSuffixes")),
                lemmaFor = lemmas::get,
                isName = names::contains,
            )
            JsonObject(
                mapOf(
                    "known" to result.known.toJson(),
                    "unknown" to result.unknown.toJson(),
                    "pending" to JsonArray(result.pending.map(::JsonPrimitive)),
                    "names" to JsonArray(result.names.map(::JsonPrimitive)),
                ),
            )
        },
        "known_check.new_words" to { i ->
            val o = i.jsonObject
            val glosses = o.getValue("glosses").jsonArray.map { StoryNewWord(it.text("word"), it.text("gloss")) }
            JsonArray(
                newWords(o.texts("surfaces"), o.strings("lemmas"), glosses).map {
                    JsonObject(mapOf("word" to JsonPrimitive(it.word), "gloss" to JsonPrimitive(it.gloss)))
                },
            )
        },
        // Kotlin's lemma cache is keyed by `LanguageDefinition.code`; there is no separate function.
        "lemma_index.language_code" to { i -> JsonPrimitive(i.jsonObject.getValue("language").text("code")) },
    )

    private fun Map<String, String>.toJson() = JsonObject(mapValues { JsonPrimitive(it.value) })

    private fun JsonObject.strings(key: String): Map<String, String> =
        getValue(key).jsonObject.mapValues { it.value.jsonPrimitive.content }

    private fun matchJson(match: KnownMatch): JsonElement {
        val kind = when (match) {
            is KnownMatch.Studied -> "studied"
            is KnownMatch.Suffixed -> "suffix"
            is KnownMatch.StemOf -> "stem"
        }
        return JsonArray(listOf(JsonPrimitive(kind), JsonPrimitive(match.word)))
    }

    private fun JsonElement.text(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    private fun JsonObject.texts(key: String): List<String> = getValue(key).jsonArray.map { it.jsonPrimitive.content }
}
