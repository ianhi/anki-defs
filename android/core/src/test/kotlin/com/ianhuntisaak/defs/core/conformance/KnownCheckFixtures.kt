package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.reader.KnownMatch
import com.ianhuntisaak.defs.core.reader.Matcher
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

/** Fixture adapters for `known_check.*` (the part ported so far). */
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
    )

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
