package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.suggestTextTitle
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.shared.DefaultModelKind
import com.ianhuntisaak.defs.core.db.FileRef
import com.ianhuntisaak.defs.core.db.FileType
import com.ianhuntisaak.defs.core.db.LastPageChange
import com.ianhuntisaak.defs.core.db.NewPage
import com.ianhuntisaak.defs.core.db.NewPdf
import com.ianhuntisaak.defs.core.db.NewText
import com.ianhuntisaak.defs.core.db.Placement
import com.ianhuntisaak.defs.core.db.TextsStore
import com.ianhuntisaak.defs.core.reader.DEFAULT_PDF_TITLE
import com.ianhuntisaak.defs.core.reader.MarkState
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.PageTranslation
import com.ianhuntisaak.defs.core.reader.ReaderLimits
import com.ianhuntisaak.defs.core.reader.Recording
import com.ianhuntisaak.defs.core.reader.RecordingKind
import com.ianhuntisaak.defs.core.reader.Text
import com.ianhuntisaak.defs.core.reader.TextHead
import com.ianhuntisaak.defs.core.reader.TextKind
import com.ianhuntisaak.defs.core.reader.TextKindRules
import com.ianhuntisaak.defs.core.reader.TextPage
import com.ianhuntisaak.defs.core.reader.TextSummary
import com.ianhuntisaak.defs.core.reader.UNTITLED
import com.ianhuntisaak.defs.core.reader.WordMark
import com.ianhuntisaak.defs.core.server.ByteRange
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.server.MultipartForm
import com.ianhuntisaak.defs.core.server.Success
import com.ianhuntisaak.defs.core.server.isMultipart
import com.ianhuntisaak.defs.core.text.longOrNull
import com.ianhuntisaak.defs.core.server.receiveForm
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondError
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.reader.PageReading
import com.ianhuntisaak.defs.core.reader.ReadJob
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.text.booleanOrNull
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.response.header
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.Route
import io.ktor.server.routing.delete
import io.ktor.server.routing.get
import io.ktor.server.routing.patch
import io.ktor.server.routing.post
import io.ktor.server.routing.put
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import java.io.IOException

@Serializable
private class TextsBody(val texts: List<TextSummary>)

@Serializable
private class TextBody(val text: Text)

@Serializable
private class TextHeadBody(val text: TextHead)

@Serializable
private class PagesBody(val pages: List<TextPage>)

@Serializable
private class PageBody(val page: TextPage)

@Serializable
private class MarkBody(val mark: WordMark)

@Serializable
private class TitleSuggestionBody(val title: String, val usage: TokenUsage)

@Serializable
private class RecordingBody(val recording: Recording)


private const val MISSING_TEXT = "Text not found"

/**
 * The Reader's Texts: the library, pages, word marks, recordings and the files they keep. Matches
 * `routes/texts.py`. Everything here is free except the title suggestion (one paid call on the cheap
 * model per tap) and `POST …/read` (one vision call per unread photo page, estimated and confirmed
 * first); neither is ever retried.
 */
fun Route.textRoutes(backend: Backend) {
    val texts = backend.texts
    val rules = TextKindRules.parseAll(backend.shared.data(DataFile.TextKinds))
    val limits = ReaderLimits.of(backend.shared.limits)
    val inputs = TextInputs(limits) { code -> backend.languages.known(code, backend.settings.settings().languageSettings) }
    val uploadLimits = mapOf("image" to limits.photoBytes, "file" to limits.pdfFileBytes, "audio" to limits.recordingBytes)

    val pageReading = PageReading(texts, backend.ai, backend.prompts, backend.circuit, backend.shared.limits.reader.suggestedTitleChars)

    suspend fun ApplicationCall.textHead(): TextHead = texts.head(textId()) ?: throw ClientError(404, MISSING_TEXT)

    fun TextHead.requires(rule: (TextKindRules) -> Boolean, what: String) {
        if (!rule(rules.getValue(kind))) throw ClientError(400, "$what is not possible for a ${kind.wire} text")
    }

    // --- Texts ---

    get("/api/reader/texts") { call.respondJson(TextsBody(texts.texts())) }

    post("/api/reader/texts") {
        val text = if (call.isMultipart()) {
            val form = call.receiveForm(uploadLimits)
            when (form.field("kind")) {
                "pdf" -> createPdfText(texts, inputs, form)
                "notes" -> {
                    val language = inputs.language(form.field("language"))
                    val title = inputs.title(form.field("title"))
                    texts.createText(newNotes(language.code, title), inputs.photoPages(form))
                }
                else -> throw ClientError(400, "kind must be notes or pdf")
            }
        } else {
            val body = call.receiveJsonObject()
            if (body["kind"].stringOrNull() != "notes") {
                throw ClientError(400, "kind must be notes (JSON) or notes/pdf (multipart)")
            }
            val language = inputs.language(body["language"].stringOrNull())
            val title = inputs.title(body["title"].stringOrNull())
            val content = inputs.content(body["content"].stringOrNull())
            texts.createText(newNotes(language.code, title), listOf(NewPage(content, PageOrigin.Paste)))
        }
        call.respondJson(TextBody(text))
    }

    get("/api/reader/texts/{text_id}") {
        call.respondJson(TextBody(texts.text(call.textId()) ?: throw ClientError(404, MISSING_TEXT)))
    }

    patch("/api/reader/texts/{text_id}") {
        val body = call.receiveJsonObject()
        val title = if ("title" in body) {
            inputs.title(body["title"].stringOrNull()).ifEmpty { throw ClientError(400, "title must not be empty") }
        } else {
            null
        }
        val lastPage = if ("lastPageId" in body) {
            val raw = body.getValue("lastPageId")
            if (raw is JsonNull) {
                LastPageChange.Clear
            } else {
                LastPageChange.Set(raw.stringOrNull() ?: throw ClientError(400, "lastPageId must be a page id or null"))
            }
        } else {
            null
        }
        call.respondJson(TextHeadBody(texts.updateText(call.textId(), title, lastPage) ?: throw ClientError(404, MISSING_TEXT)))
    }

    delete("/api/reader/texts/{text_id}") {
        if (!texts.deleteText(call.textId())) throw ClientError(404, MISSING_TEXT)
        call.respondJson(Success())
    }

    get("/api/reader/texts/{text_id}/file") {
        val pdf = call.textHead().pdf
        val ref = pdf?.takeIf { it.hasFile }?.let { FileRef(it.fileHash, FileType.Pdf) }
        call.respondStored(texts, ref, "No file")
    }

    // --- Pages ---

    post("/api/reader/texts/{text_id}/pages") {
        val head = call.textHead()
        head.requires(TextKindRules::addPages, "Adding pages")
        val (placement, pages) = if (call.isMultipart()) {
            val form = call.receiveForm(uploadLimits)
            inputs.placement(form) to inputs.photoPages(form)
        } else {
            val body = call.receiveJsonObject()
            inputs.placement(body) to inputs.contents(body["contents"]).map { NewPage(it, PageOrigin.Paste) }
        }
        val added = texts.addPages(head.id, pages, placement ?: Placement.Last, limits.textPages)
        call.respondJson(PagesBody(added))
    }

    patch("/api/reader/texts/{text_id}/pages/{page_id}") {
        val head = call.textHead()
        val body = call.receiveJsonObject()
        val content = if ("content" in body) {
            head.requires(TextKindRules::editPages, "Editing pages")
            inputs.content(body["content"].stringOrNull())
        } else {
            null
        }
        val move = inputs.placement(body)
        if (move != null) head.requires(TextKindRules::movePages, "Moving pages")
        val page = texts.updatePage(head.id, call.pageId(), content, move) ?: throw ClientError(404, "Page not found")
        call.respondJson(PageBody(page))
    }

    delete("/api/reader/texts/{text_id}/pages/{page_id}") {
        val head = call.textHead()
        head.requires(TextKindRules::deletePages, "Deleting pages")
        if (!texts.deletePage(head.id, call.pageId())) throw ClientError(404, "Page not found")
        call.respondJson(Success())
    }

    put("/api/reader/texts/{text_id}/pages/{page_id}/translation") {
        val body = call.receiveJsonObject()
        val revision = body["revision"].longOrNull()?.takeIf { it in Int.MIN_VALUE..Int.MAX_VALUE }?.toInt()
            ?: throw ClientError(400, "revision must be the page's revision")
        val sentences = inputs.textList(body["sentences"], "sentences")
        val translations = inputs.textList(body["translations"], "translations")
        inputs.checkTranslationSize(sentences, translations)
        val page = texts.saveTranslation(call.textId(), call.pageId(), revision, PageTranslation(sentences, translations))
            ?: throw ClientError(404, "Page not found")
        call.respondJson(PageBody(page))
    }

    get("/api/reader/texts/{text_id}/pages/{page_id}/image") {
        call.respondStored(texts, texts.pageImage(call.textId(), call.pageId()), "No image")
    }

    put("/api/reader/texts/{text_id}/pages/{page_id}/image") {
        val head = call.textHead()
        val kindRules = rules.getValue(head.kind)
        if (!kindRules.retakePhotos && !kindRules.scanPages) throw ClientError(400, "A ${head.kind.wire} page has no photo")
        val photo = inputs.photos(call.receiveForm(uploadLimits), maxCount = 1).single()
        val page = texts.setPageImage(head.id, call.pageId(), photo, clearContent = kindRules.retakePhotos, requireUnread = !kindRules.retakePhotos)
            ?: throw ClientError(404, "Page not found")
        call.respondJson(PageBody(page))
    }

    // --- Title suggestion (paid) ---

    // --- Reading photo pages (the one paid route of the Reader) ---

    post("/api/reader/texts/{text_id}/read") {
        val head = call.textHead()
        val body = call.receiveJsonObject()
        val wanted = when (val raw = body["pageIds"]) {
            null, is JsonNull -> null
            is JsonArray -> raw.map { it.stringOrNull() ?: throw ClientError(400, "pageIds must be a list of page ids") }.toSet()
            else -> throw ClientError(400, "pageIds must be a list of page ids")
        }
        val pages = texts.unreadImagePages(head.id).filter { wanted == null || it.pageId in wanted }
        // Count only: lets the client ask the user to confirm before any AI call.
        if (body["estimateOnly"].booleanOrNull() == true) return@post call.respondJson(PlannedCallsResponse(pages.size))
        val maxPages = backend.shared.limits.reader.readJobMaxPages
        if (pages.size > maxPages) {
            throw ClientError(400, "too many pages for one job (got ${pages.size}, max $maxPages); send pageIds")
        }
        requireConfirmation(body["confirmedCalls"], pages.size, backend.shared.limits.aiBreaker.confirmAboveCalls)?.let {
            return@post call.respondJson(it, HttpStatusCode.Conflict)
        }
        val language = backend.languages.knownOrPrimary(head.language, backend.settings.settings().languageSettings)
        call.respondEventStream(backend.shared.limits.stream, pageReading.events(ReadJob(head.id, language, pages)))
    }

    post("/api/reader/texts/{text_id}/title-suggestion") {
        val text = texts.text(call.textId()) ?: throw ClientError(404, MISSING_TEXT)
        val first = text.pages.firstNotNullOfOrNull { it.content?.takeIf(String::isNotEmpty) }
            ?: throw ClientError(400, "Nothing to name yet: no page has been read")
        val language = backend.languages.knownOrPrimary(text.head.language, backend.settings.settings().languageSettings)
        val prompt = backend.prompts.textTitle(first, language)
        val cheap = backend.shared.models.defaultModel(DefaultModelKind.Cheap)
        val suggestion = try {
            backend.ai.suggestTextTitle(prompt, cheap, backend.shared.limits.reader.suggestedTitleChars)
        } catch (e: AiRequestException.Rejected) {
            throw ClientError(e.status, e.userMessage())
        } catch (e: AiRequestException.Unreachable) {
            throw ClientError(500, "Could not suggest a title: ${e.message}")
        } catch (e: MissingApiKeyError) {
            throw ClientError(MISSING_KEY_STATUS, e.message.orEmpty())
        }
        val title = suggestion.title ?: throw ClientError(422, "No title suggested")
        call.respondJson(TitleSuggestionBody(title, TokenUsage.of(suggestion.usage)))
    }

    // --- Word marks ---

    put("/api/reader/texts/{text_id}/marks") {
        val body = call.receiveJsonObject()
        val surface = inputs.markSurface(body["surface"].stringOrNull())
        val state = body["state"].stringOrNull()?.let(MarkState::fromWire) ?: throw ClientError(400, "state must be lookedUp or added")
        val mark = texts.putMark(call.textId(), surface, state) ?: throw ClientError(404, MISSING_TEXT)
        call.respondJson(MarkBody(mark))
    }

    // --- Recordings ---

    post("/api/reader/texts/{text_id}/recordings") {
        val head = call.textHead()
        val form = call.receiveForm(uploadLimits)
        val kind = RecordingKind.fromWire(form.field("kind"))?.takeIf { it != RecordingKind.Tts }
            ?: throw ClientError(400, "kind must be self, native or upload")
        val label = inputs.label(form.field("label"))
        val durationMs = inputs.durationMs(form.field("durationMs"))
        val covered = inputs.coveredPages(form.field("pageIds"))
        val audio = inputs.audio(form.file("audio"))
        val recording = texts.addRecording(head.id, kind, label, audio, durationMs, covered) ?: throw ClientError(404, MISSING_TEXT)
        call.respondJson(RecordingBody(recording))
    }

    get("/api/reader/texts/{text_id}/recordings/{recording_id}") {
        call.respondStored(texts, texts.recordingFile(call.textId(), call.recordingId()), "Recording not found")
    }

    patch("/api/reader/texts/{text_id}/recordings/{recording_id}") {
        val body = call.receiveJsonObject()
        val label = if ("label" in body) {
            inputs.label(body["label"].stringOrNull()).ifEmpty { throw ClientError(400, "label must not be empty") }
        } else {
            null
        }
        val segments = if ("segments" in body) inputs.segments(body["segments"]) else null
        val recording = texts.updateRecording(call.textId(), call.recordingId(), label, segments)
            ?: throw ClientError(404, "Recording not found")
        call.respondJson(RecordingBody(recording))
    }

    delete("/api/reader/texts/{text_id}/recordings/{recording_id}") {
        if (!texts.deleteRecording(call.textId(), call.recordingId())) throw ClientError(404, "Recording not found")
        call.respondJson(Success())
    }
}

/** A new notes Text: titled by the user, or following its first page until renamed. */
private fun newNotes(language: String, title: String) =
    NewText(language, title.ifEmpty { UNTITLED }, TextKind.Notes, titleAuto = title.isEmpty())

/**
 * A PDF Text from the form's file, title (the file name without `.pdf`) and per-page text. The
 * same file in the same language is the Text already made from it.
 */
private suspend fun createPdfText(texts: TextsStore, inputs: TextInputs, form: MultipartForm): Text {
    val language = inputs.language(form.field("language"))
    val upload = inputs.pdf(form.file("file"))
    val pages = inputs.pdfPages(form.field("pages"))
    val fileName = form.field("fileName")
    val withoutExtension = if (fileName.endsWith(".pdf", ignoreCase = true)) fileName.dropLast(".pdf".length) else fileName
    val title = inputs.title(withoutExtension).ifEmpty { DEFAULT_PDF_TITLE }
    val pdf = NewPdf(fileName, textLayer = form.field("textLayer") == "true", file = upload)
    return texts.openPdfText(language.code, title, pdf, pages)
}

private fun ApplicationCall.textId(): String = checkNotNull(parameters["text_id"]) { "route has a {text_id}" }

private fun ApplicationCall.pageId(): String = checkNotNull(parameters["page_id"]) { "route has a {page_id}" }

private fun ApplicationCall.recordingId(): String = checkNotNull(parameters["recording_id"]) { "route has a {recording_id}" }

/**
 * Answers with a stored file (byte ranges supported, so a player can seek); a 404 [missing] when there
 * is no such file or it is gone from disk.
 */
private suspend fun ApplicationCall.respondStored(texts: TextsStore, ref: FileRef?, missing: String) {
    val bytes = ref?.let {
        try {
            texts.readFile(it)
        } catch (e: IOException) {
            null
        }
    }
    if (ref == null || bytes == null) throw ClientError(404, missing)
    val type = ContentType.parse(ref.type.mime)
    response.header(HttpHeaders.AcceptRanges, "bytes")
    when (val range = request.headers[HttpHeaders.Range]?.let { ByteRange.parse(it, bytes.size) }) {
        null -> respondBytes(bytes, type)
        ByteRange.Unsatisfiable -> {
            response.header(HttpHeaders.ContentRange, "bytes */${bytes.size}")
            respondError(HttpStatusCode.RequestedRangeNotSatisfiable, "Requested Range Not Satisfiable")
        }
        is ByteRange.Part -> {
            response.header(HttpHeaders.ContentRange, "bytes ${range.first}-${range.last}/${bytes.size}")
            respondBytes(bytes.copyOfRange(range.first, range.last + 1), type, HttpStatusCode.PartialContent)
        }
    }
}
