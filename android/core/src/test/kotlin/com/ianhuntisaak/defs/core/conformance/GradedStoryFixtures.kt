package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.anki.KnownWords
import com.ianhuntisaak.defs.core.reader.StoryReading
import com.ianhuntisaak.defs.core.reader.cleanStory
import com.ianhuntisaak.defs.core.reader.promptWords
import com.ianhuntisaak.defs.core.reader.splitParagraph
import com.ianhuntisaak.defs.core.shared.Limits
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Fixture adapters for `graded_story.*` (the pure parts of the graded reader). */
object GradedStoryFixtures {
    fun functions(limits: () -> Limits): Map<String, (JsonElement) -> JsonElement> = mapOf(
        "graded_story.prompt_words" to { i ->
            val words = KnownWords(i.texts("headwords"), i.texts("forms")).promptWords(limits().story.maxPromptWords)
            JsonArray(words.map(::JsonPrimitive))
        },
        "graded_story.split_paragraph" to { i ->
            val o = i.jsonObject
            val cap = o["cap"]?.jsonPrimitive?.int ?: limits().tts.maxSpeakChars
            JsonArray(splitParagraph(o.getValue("text").jsonPrimitive.content, cap).map(::JsonPrimitive))
        },
        "graded_story.clean_story" to { i ->
            val reading = cleanStory(i.jsonObject["parsed"], limits().story, limits().tts.maxSpeakChars)
            // A reply with no story is the fixtures' `value_error`.
            val story = when (reading) {
                is StoryReading.Story -> reading.story
                is StoryReading.Unusable -> throw IllegalArgumentException(reading.reason)
            }
            JsonObject(
                mapOf(
                    "title" to JsonPrimitive(story.title),
                    "titleTranslation" to JsonPrimitive(story.titleTranslation),
                    "paragraphs" to JsonArray(story.paragraphs.map(::JsonPrimitive)),
                    "newWords" to JsonArray(
                        story.glosses.map { JsonObject(mapOf("word" to JsonPrimitive(it.word), "gloss" to JsonPrimitive(it.gloss))) },
                    ),
                ),
            )
        },
    )

    private fun JsonElement.texts(key: String): List<String> = jsonObject.getValue(key).jsonArray.map { it.jsonPrimitive.content }
}
