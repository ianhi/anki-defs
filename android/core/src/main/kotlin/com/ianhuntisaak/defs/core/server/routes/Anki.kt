package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.anki.Distractor
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.ai.distractors
import com.ianhuntisaak.defs.core.ai.DistractorOutcome
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.CardType
import com.ianhuntisaak.defs.core.anki.CreatedCard
import com.ianhuntisaak.defs.core.anki.NoteContent
import com.ianhuntisaak.defs.core.anki.NoteDeletion
import com.ianhuntisaak.defs.core.anki.NoteInfo
import com.ianhuntisaak.defs.core.anki.NoteTypeIssue
import com.ianhuntisaak.defs.core.anki.PendingMigration
import com.ianhuntisaak.defs.core.anki.TemplateOverride
import com.ianhuntisaak.defs.core.anki.TemplateUpdate
import com.ianhuntisaak.defs.core.anki.VocabTemplates
import com.ianhuntisaak.defs.core.anki.clozeText
import com.ianhuntisaak.defs.core.language.AvailableLanguage
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.receiveText
import io.ktor.server.routing.Route
import io.ktor.server.routing.delete
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable

@Serializable
private data class DecksResponse(val decks: List<String>)

@Serializable
private data class ModelsResponse(val models: List<String>)

@Serializable
private data class FieldsResponse(val fields: List<String>)

@Serializable
private data class NotesResponse(val notes: List<NoteInfo>)

@Serializable
private data class NoteResponse(val note: NoteInfo)

@Serializable
private data class LanguagesResponse(val languages: List<AvailableLanguage>)

@Serializable
private data class IssuesResponse(val issues: List<NoteTypeIssue>)

@Serializable
private data class SuccessResponse(val success: Boolean = true)

/** The 409 body that asks the client to confirm adding fields to an existing note type. */
@Serializable
private data class MigrationRequiredResponse(val migrations: List<PendingMigration>, val migrationRequired: Boolean = true)

@Serializable
private data class TemplatesUpdatedResponse(val modelName: String, val version: Int, val updated: Boolean = true)

@Serializable
private data class SearchRequest(val query: String = "")

/** `POST /api/anki/notes` (`CreateNoteRequest` in `shared/types.ts`); [cardType] stays text so an unknown one gets the route's own message. */
@Serializable
private data class CreateNoteRequest(
    val deck: String = "",
    val cardType: String = CardType.Vocab.wire,
    val word: String = "",
    val definition: String = "",
    val nativeDefinition: String = "",
    val example: String = "",
    val translation: String = "",
    val vocabTemplates: VocabTemplates? = null,
    val tags: List<String>? = null,
    val approveMigration: Boolean = false,
) {
    val content get() = NoteContent(word, definition, nativeDefinition, example, translation)
}

@Serializable
private data class UpdateTemplatesRequest(
    val modelName: String = "",
    val templates: Map<String, TemplateOverride>? = null,
    val css: String? = null,
)

/** Runs Anki work off the request thread; an unreachable collection is a 500 with its message, as in Python. */
private suspend fun <T> onAnki(block: suspend () -> T): T = withContext(Dispatchers.IO) {
    try {
        block()
    } catch (e: AnkiUnavailable) {
        throw ClientError(500, e.message ?: "Anki is unavailable")
    }
}

private fun ApplicationCall.noteId(): Long = parameters["id"]?.toLongOrNull() ?: throw ClientError(404, "Not Found")

/**
 * The Anki routes; matches `routes/anki.py` except `comprehensibility` and `merge-templates`
 * (both paid; see `android/route-status.json`).
 */
fun Route.ankiRoutes(backend: Backend) {
    val anki = backend.anki
    val languages = backend.languages
    get("/api/anki/decks") { call.respondJson(DecksResponse(onAnki { anki.decks() })) }

    get("/api/anki/models") { call.respondJson(ModelsResponse(onAnki { anki.models() })) }

    get("/api/anki/models/{name}/fields") {
        val name = call.parameters["name"].orEmpty()
        call.respondJson(FieldsResponse(onAnki { anki.modelFields(name) }))
    }

    post("/api/anki/search") {
        val query = call.receiveJson<SearchRequest>().query
        if (query.isEmpty()) throw ClientError(400, "Query is required")
        call.respondJson(NotesResponse(onAnki { anki.searchNotes(query) }))
    }

    post("/api/anki/notes") {
        val request = call.receiveJson<CreateNoteRequest>()
        val type = request.validated()
        val migrations = if (request.approveMigration) emptyList() else onAnki { anki.pendingMigrations(request.deck, listOf(type)) }
        if (migrations.isNotEmpty()) {
            call.respondJson(MigrationRequiredResponse(migrations), HttpStatusCode.Conflict)
            return@post
        }
        call.respondJson(addCard(backend, request, type))
    }

    get("/api/anki/notes/{id}") {
        val id = call.noteId()
        val note = onAnki { anki.note(id) } ?: throw ClientError(404, "Note not found")
        call.respondJson(NoteResponse(note))
    }

    delete("/api/anki/notes/{id}") {
        val id = call.noteId()
        when (onAnki { anki.deleteNote(id) }) {
            NoteDeletion.Deleted -> call.respondJson(SuccessResponse())
            NoteDeletion.NotFound -> throw ClientError(404, "Note not found")
            NoteDeletion.NotDeletable -> throw ClientError(403, "Cannot delete notes not created by this app")
        }
    }

    post("/api/anki/sync") {
        onAnki { anki.sync() }
        call.respondJson(SuccessResponse())
    }

    get("/api/anki/status") { call.respondJson(withContext(Dispatchers.IO) { anki.status() }) }

    get("/api/anki/languages") { call.respondJson(LanguagesResponse(languages.available())) }

    get("/api/anki/health-check") { call.respondJson(IssuesResponse(onAnki { anki.templateIssues() })) }

    post("/api/anki/update-templates") {
        val request = call.receiveJson<UpdateTemplatesRequest>()
        if (request.modelName.isEmpty()) throw ClientError(400, "modelName is required")
        val update = onAnki { anki.updateTemplates(request.modelName, request.templates.orEmpty(), request.css) }
        when (update) {
            is TemplateUpdate.Updated -> call.respondJson(TemplatesUpdatedResponse(update.modelName, update.version))
            is TemplateUpdate.Refused -> throw ClientError(400, update.message)
        }
    }
}

/** The card type of a valid request; the first missing piece is a 400, in the order Python checks. */
private fun CreateNoteRequest.validated(): CardType {
    if (deck.isEmpty()) throw ClientError(400, "deck is required")
    val type = CardType.entries.firstOrNull { it.wire == cardType } ?: throw ClientError(400, "Invalid cardType: $cardType")
    if (word.isEmpty() && type == CardType.Vocab) throw ClientError(400, "word is required for vocab cards")
    if (type == CardType.McCloze && (word.isEmpty() || definition.isEmpty() || example.isEmpty())) {
        throw ClientError(400, "word, definition and example are required for mcCloze cards")
    }
    return type
}

/**
 * Adds the card, in Python's order: a cloze sentence with nothing to blank is refused first, then
 * a multiple-choice cloze makes its one paid distractor call, then the note is written. Audio is
 * left out (`AudioClips` is a Phase 2 seam).
 */
private suspend fun addCard(backend: Backend, request: CreateNoteRequest, type: CardType): CreatedCard {
    try {
        // Refuse a sentence with nothing to blank out before paying for distractors.
        if (type != CardType.Vocab) clozeText(request.word, request.example)
        val distractors = if (type == CardType.McCloze) distractorsFor(backend, request) else emptyList()
        return onAnki {
            backend.anki.createCard(
                deck = request.deck,
                type = type,
                content = request.content,
                vocabTemplates = request.vocabTemplates,
                distractors = distractors,
                tags = request.tags.orEmpty(),
            )
        }
    } catch (e: IllegalArgumentException) {
        throw ClientError(400, e.message ?: "Invalid card")
    }
}

/**
 * A multiple-choice card's wrong options: one paid call, made before the note exists, never
 * retried. A failed or unusable reply is a 502 and no note is written.
 */
private suspend fun distractorsFor(backend: Backend, request: CreateNoteRequest): List<Distractor> {
    val language = backend.languages.forDeck(request.deck, backend.settings.settings().languageSettings)
    val prompt = backend.prompts.distractors(request.word, request.example, request.definition, language)
    val outcome = try {
        backend.ai.distractors(prompt, request.word)
    } catch (e: AiRequestException) {
        throw ClientError(502, e.userMessage())
    }
    return when (outcome) {
        is DistractorOutcome.Ready -> outcome.distractors
        is DistractorOutcome.Unusable -> throw ClientError(502, "Could not generate distractors: ${outcome.reason}")
    }
}
