package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.prompts.ChatMode
import com.ianhuntisaak.defs.core.prompts.selectPrompt
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable

/** What `POST /api/prompts/preview` reads: the chat request without its deck, context or model. */
@Serializable
private class PromptPreviewRequest(
    val newMessage: String = "",
    val highlightedWords: List<String> = emptyList(),
    @Serializable(with = LenientChatMode::class) val mode: ChatMode? = null,
)

@Serializable
private class PromptPreview(val mode: ChatMode, val systemPrompt: String, val userMessage: String)

/**
 * The prompt a chat message would send, without sending it. Free: no AI call. Rendered in the
 * primary language, as `routes/prompts.py` does (the chat deck's language is not consulted).
 */
fun Route.promptRoutes(backend: Backend) {
    post("/api/prompts/preview") {
        val request = call.receiveJson<PromptPreviewRequest>()
        if (request.newMessage.isEmpty()) throw ClientError(400, "newMessage is required")
        val settings = backend.settings.settings()
        val language = backend.languages.resolve(settings.languageSettings.primaryCode, settings.languageSettings)
        val selection = backend.prompts.selectPrompt(
            backend.prompts.systemPrompts(language, settings.showTransliteration),
            request.newMessage,
            request.highlightedWords,
            englishToTarget = request.mode == ChatMode.EnglishToTarget,
        )
        call.respondJson(PromptPreview(selection.mode, selection.systemPrompt, selection.userMessage))
    }
}
