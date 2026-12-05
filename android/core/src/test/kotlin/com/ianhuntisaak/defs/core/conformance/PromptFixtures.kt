package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.prompts.LemmaForm
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.prompts.StoryRequest
import com.ianhuntisaak.defs.core.prompts.SystemPrompts
import com.ianhuntisaak.defs.core.prompts.WordDefinition
import com.ianhuntisaak.defs.core.prompts.clozeExtract
import com.ianhuntisaak.defs.core.prompts.clozeTranscribe
import com.ianhuntisaak.defs.core.prompts.pdfPassageExtract
import com.ianhuntisaak.defs.core.prompts.pdfScout
import com.ianhuntisaak.defs.core.prompts.pdfVocabExtract
import com.ianhuntisaak.defs.core.prompts.photoExtract
import com.ianhuntisaak.defs.core.prompts.photoGenerate
import com.ianhuntisaak.defs.core.prompts.selectPrompt
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.SharedFiles
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Adapters for the `prompt_builder.*` fixtures: the case input into a typed call, the typed prompt back into JSON. */
internal fun promptFunctions(shared: () -> SharedFiles): Map<String, (JsonElement) -> JsonElement> {
    val builder by lazy { PromptBuilder(shared()) }

    /** The case's `language` code resolved the way Python's fixture adapter does: the file itself, no settings. */
    fun JsonElement.language(): LanguageDefinition = shared().languages.getValue(jsonObject.getValue("language").jsonPrimitive.content)

    fun JsonElement.text(key: String) = jsonObject.getValue(key).jsonPrimitive.content
    fun JsonElement.optText(key: String) = jsonObject[key]?.jsonPrimitive?.contentOrNull
    fun JsonElement.transliteration() = jsonObject.getValue("transliteration").jsonPrimitive.boolean
    fun JsonElement.strings(key: String) = jsonObject[key]?.jsonArray?.map { it.jsonPrimitive.content }.orEmpty()

    fun pair(p: PromptPair): JsonElement = buildJsonObject {
        put("system", JsonPrimitive(p.system))
        put("user", JsonPrimitive(p.user))
    }

    fun systemPrompts(p: SystemPrompts): JsonElement = buildJsonObject {
        put("word", JsonPrimitive(p.word))
        put("focusedWords", JsonPrimitive(p.focusedWords))
        put("englishToTarget", JsonPrimitive(p.englishToTarget))
        put("englishToTargetFocused", JsonPrimitive(p.englishToTargetFocused))
        put("sentence", JsonPrimitive(p.sentence))
    }

    fun JsonObject.toSystemPrompts() = SystemPrompts(
        word = getValue("word").jsonPrimitive.content,
        focusedWords = getValue("focusedWords").jsonPrimitive.content,
        englishToTarget = getValue("englishToTarget").jsonPrimitive.content,
        englishToTargetFocused = getValue("englishToTargetFocused").jsonPrimitive.content,
        sentence = getValue("sentence").jsonPrimitive.content,
    )

    return mapOf(
        "prompt_builder.render_prompt" to { i ->
            JsonPrimitive(builder.render(i.text("template"), i.language(), i.transliteration()))
        },
        "prompt_builder.get_system_prompts" to { i -> systemPrompts(builder.systemPrompts(i.language(), i.transliteration())) },
        "prompt_builder.select_prompt" to { i ->
            val selection = builder.selectPrompt(
                prompts = i.jsonObject.getValue("prompts").jsonObject.toSystemPrompts(),
                message = i.text("message"),
                highlightedWords = i.strings("highlightedWords"),
                userContext = i.optText("userContext"),
                englishToTarget = i.optText("mode") == "english-to-target",
            )
            buildJsonObject {
                put("mode", JsonPrimitive(selection.mode.wire))
                put("systemPrompt", JsonPrimitive(selection.systemPrompt))
                put("userMessage", JsonPrimitive(selection.userMessage))
            }
        },
        "prompt_builder.get_relemmatize_prompt" to { i ->
            JsonPrimitive(builder.relemmatize(i.text("word"), i.optText("sentence"), i.language()))
        },
        "prompt_builder.get_shorten_prompt" to { i ->
            pair(builder.shorten(i.text("sentence"), i.text("word"), i.language(), previous = i.optText("previous"), note = i.optText("note")))
        },
        "prompt_builder.get_lemmatize_batch_prompt" to { i ->
            val forms = Json.decodeFromJsonElement<List<LemmaForm>>(i.jsonObject.getValue("forms"))
            pair(builder.lemmatizeBatch(forms, i.language()))
        },
        "prompt_builder.get_graded_story_prompt" to { i ->
            val request = StoryRequest(
                knownWords = i.strings("knownWords"),
                lengthWords = i.jsonObject.getValue("lengthWords").jsonPrimitive.int,
                targetKnownPct = i.jsonObject.getValue("targetKnownPct").jsonPrimitive.int,
                level = i.text("level"),
                topic = i.optText("topic").orEmpty(),
                targetWords = i.strings("targetWords"),
            )
            pair(builder.gradedStory(request, i.language()))
        },
        "prompt_builder.build_reader_transcribe_prompt" to { i -> pair(builder.readerTranscribe(i.language())) },
        "prompt_builder.build_template_merge_prompt" to { i -> pair(builder.templateMerge(i.text("current"), i.text("proposed"))) },
        "prompt_builder.build_text_title_prompt" to { i -> pair(builder.textTitle(i.text("text"), i.language())) },
        "prompt_builder.get_translate_passage_prompt" to { i ->
            pair(builder.translatePassage(i.strings("sentences"), i.text("passage"), i.language()))
        },
        "prompt_builder.get_distractor_prompt" to { i ->
            pair(builder.distractors(i.text("word"), i.text("sentence"), i.text("definition"), i.language()))
        },
        "prompt_builder.build_cloze_extract_prompt" to { i ->
            pair(builder.clozeExtract(i.text("transcription"), i.language(), i.transliteration()))
        },
        "prompt_builder.build_photo_generate_prompt" to { i ->
            val pairs = Json.decodeFromJsonElement<List<WordDefinition>>(i.jsonObject.getValue("pairs"))
            pair(builder.photoGenerate(pairs, i.language(), i.transliteration()))
        },
        "prompt_builder.build_pdf_scout_prompt" to { i ->
            pair(builder.pdfScout(i.jsonObject.getValue("sections").jsonArray, i.language()))
        },
        "prompt_builder.build_pdf_vocab_extract_prompt" to { i ->
            pair(builder.pdfVocabExtract(i.text("sectionText"), i.language()))
        },
        "prompt_builder.build_pdf_passage_extract_prompt" to { i ->
            pair(builder.pdfPassageExtract(i.text("passageText"), i.text("glossaryText"), i.language(), i.transliteration()))
        },
        "prompt_builder.build_photo_extract_prompt" to { i ->
            pair(builder.photoExtract(i.language(), i.optText("instructions").orEmpty()))
        },
        "prompt_builder.build_cloze_transcribe_prompt" to { _ -> pair(builder.clozeTranscribe()) },
    )
}
