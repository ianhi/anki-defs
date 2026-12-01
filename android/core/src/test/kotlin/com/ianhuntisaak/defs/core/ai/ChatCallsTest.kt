package com.ianhuntisaak.defs.core.ai

import kotlinx.serialization.json.Json
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs

class ChatCallsTest {
    @Test
    fun aRejectedRequestTellsTheUserWhatToDo() {
        val message = AiRequestException.Rejected(401, "bad key").userMessage()
        assertEquals("AI provider returned HTTP 401 — check your API key in Settings.\n\nbad key", message)
    }

    @Test
    fun aLongProviderMessageIsCutAt500Characters() {
        val message = AiRequestException.Rejected(500, "x".repeat(600)).userMessage()
        assertEquals("AI provider returned HTTP 500\n\n${"x".repeat(500)}…", message)
    }

    private fun distractors(json: String, word: String = "বই") = usableDistractors(Json.parseToJsonElement(json), word)

    @Test
    fun distractorsMustBeDistinctNonBlankAndNotTheAnswer() {
        val reply = """{"distractors": [
            {"word": " বই ", "definition": "the answer itself"},
            {"word": "খাতা", "definition": "notebook"},
            {"word": "খাতা", "definition": "repeated"},
            {"word": "কলম", "definition": ""},
            {"word": "কলম", "definition": "pen"},
            {"word": "চেয়ার", "definition": "chair"},
            {"word": "টেবিল", "definition": "table"}]}"""
        val ready = assertIs<DistractorOutcome.Ready>(distractors(reply))
        assertEquals(listOf("খাতা", "কলম", "চেয়ার"), ready.distractors.map { it.word })
    }

    @Test
    fun tooFewUsableDistractorsIsRefusedNotPadded() {
        val unusable = assertIs<DistractorOutcome.Unusable>(distractors("""{"distractors": [{"word": "খাতা", "definition": "notebook"}]}"""))
        assertEquals("The model returned 1 usable distractors, 3 are needed. Try again.", unusable.reason)
    }
}
