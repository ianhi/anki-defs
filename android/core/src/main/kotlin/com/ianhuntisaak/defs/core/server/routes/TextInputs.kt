package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.db.FileType
import com.ianhuntisaak.defs.core.db.NewPage
import com.ianhuntisaak.defs.core.db.Placement
import com.ianhuntisaak.defs.core.db.SegmentDraft
import com.ianhuntisaak.defs.core.db.Upload
import com.ianhuntisaak.defs.core.db.sniffAudio
import com.ianhuntisaak.defs.core.db.sniffImage
import com.ianhuntisaak.defs.core.db.sniffPdf
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.ReaderLimits
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.server.MultipartForm
import com.ianhuntisaak.defs.core.text.longOrNull
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.tooLarge
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import com.ianhuntisaak.defs.core.text.codePointLength

/**
 * Turns what the Reader routes receive (JSON values and form fields) into typed values, or the 400
 * Python answers with, before anything is stored or any AI call is made. Matches the parsing
 * helpers of `routes/texts.py` and `routes/_helpers.read_upload` / `read_photos`.
 */
internal class TextInputs(
    private val limits: ReaderLimits,
    private val knownLanguage: suspend (String) -> LanguageDefinition?,
) {
    /** The language of a Text; its code must be one the app knows. */
    suspend fun language(raw: String?): LanguageDefinition {
        val code = raw?.let(String::trimSpace)?.takeIf { it.isNotEmpty() } ?: throw ClientError(400, "language is required")
        if (code.codePointLength() > limits.languageCodeChars) throw tooLarge("language", code.codePointLength(), limits.languageCodeChars)
        return knownLanguage(code) ?: throw ClientError(400, "unknown language: $code")
    }

    /** A title the user typed (`""` when none). */
    fun title(raw: String?): String {
        val title = raw?.let(String::trimSpace).orEmpty()
        if (title.codePointLength() > limits.textTitleChars) throw tooLarge("title", title.codePointLength(), limits.textTitleChars)
        return title
    }

    /** One page's text: not blank, within the page limit. */
    fun content(raw: String?): String {
        if (raw == null || raw.trimSpace().isEmpty()) throw ClientError(400, "content must be non-empty text")
        if (raw.codePointLength() > limits.textPageChars) throw tooLarge("text", raw.codePointLength(), limits.textPageChars)
        return raw
    }

    /** The pasted pages of an add request. */
    fun contents(raw: JsonElement?): List<String> {
        val items = (raw as? JsonArray)?.takeIf { it.isNotEmpty() }
            ?: throw ClientError(400, "contents must be a non-empty list of page texts")
        if (items.size > limits.pagesPerAdd) throw tooLarge("pages", items.size, limits.pagesPerAdd, "pages")
        return items.map { content(it.stringOrNull()) }
    }

    /** Where a page goes: null when the request does not say, first for `null` or `""`, else after a page. */
    fun placement(body: JsonObject): Placement? {
        if ("after" !in body) return null
        val raw = body.getValue("after")
        return when {
            raw is JsonNull -> Placement.First
            raw.stringOrNull() == "" -> Placement.First
            raw.stringOrNull() != null -> Placement.After(checkNotNull(raw.stringOrNull()))
            else -> throw ClientError(400, "after must be a page id or null")
        }
    }

    /** Where a page goes, from a form: null when `after` is not sent, first when it is empty. */
    fun placement(form: MultipartForm): Placement? =
        if (!form.has("after")) null else form.field("after").let { if (it.isEmpty()) Placement.First else Placement.After(it) }

    /** An unread photo page for each photo of the form, in upload order. */
    fun photoPages(form: MultipartForm, maxCount: Int = limits.pagesPerAdd): List<NewPage> =
        photos(form, maxCount).map { NewPage(null, PageOrigin.Photo, it) }

    /** Every photo of the form's `image` field: each a JPEG, PNG or WebP within the size limit; one bad one refuses all. */
    fun photos(form: MultipartForm, maxCount: Int): List<Upload> = readPhotos(form, maxCount, limits.photoBytes)

    fun pdf(bytes: ByteArray?): Upload = checkedUpload(bytes, limits.pdfFileBytes, "PDF", ::sniffPdf, "file is not a PDF")

    fun audio(bytes: ByteArray?): Upload =
        checkedUpload(bytes, limits.recordingBytes, "audio", ::sniffAudio, "not an audio file this app can store")

    /** A recording's label (`""` is none). */
    fun label(raw: String?): String {
        val label = raw?.let(String::trimSpace).orEmpty()
        if (label.codePointLength() > limits.recordingLabelChars) throw tooLarge("label", label.codePointLength(), limits.recordingLabelChars)
        return label
    }

    /** The `segments` of a recording update: `[{pageId, startMs?}]`, each page once. */
    fun segments(raw: JsonElement?): List<SegmentDraft> {
        val items = (raw as? JsonArray)?.takeIf { it.size <= limits.textPages }
            ?: throw ClientError(400, "segments must be a list of {pageId, startMs}")
        val drafts = items.map { item ->
            val segment = item as? JsonObject ?: throw ClientError(400, "each segment needs a pageId")
            val pageId = segment["pageId"].stringOrNull() ?: throw ClientError(400, "each segment needs a pageId")
            SegmentDraft(pageId, startMs(segment["startMs"]))
        }
        return drafts.requireDistinctPages()
    }

    /** The pages an uploaded recording covers: the form's `pageIds`, a JSON list of page ids (may be empty). */
    fun coveredPages(raw: String): List<SegmentDraft> {
        val parsed = try {
            Json.parseToJsonElement(raw.ifEmpty { "[]" })
        } catch (e: SerializationException) {
            throw ClientError(400, "pageIds must be a JSON list")
        }
        val ids = parsed as? JsonArray ?: throw ClientError(400, "pageIds must be a JSON list")
        if (ids.size > limits.textPages) throw ClientError(400, "segments must be a list of {pageId, startMs}")
        return ids.map { SegmentDraft(it.stringOrNull() ?: throw ClientError(400, "each segment needs a pageId")) }
            .requireDistinctPages()
    }

    /** The milliseconds of a recording from the form: a whole number, digits only. */
    fun durationMs(raw: String): Long =
        raw.takeIf { it.isNotEmpty() && it.all { c -> c in '0'..'9' } }?.toLongOrNull()
            ?: throw ClientError(400, "durationMs must be a whole number")

    /** The word of a mark, trimmed and lowercased. */
    fun markSurface(raw: String?): String {
        if (raw == null || raw.trimSpace().isEmpty()) throw ClientError(400, "surface is required")
        val surface = raw.trimSpace().lowercase(java.util.Locale.ROOT)
        if (surface.codePointLength() > limits.markSurfaceChars) throw tooLarge("surface", surface.codePointLength(), limits.markSurfaceChars)
        return surface
    }

    /** A list of text of the translation body. */
    fun textList(raw: JsonElement?, what: String): List<String> {
        val items = raw as? JsonArray
        return items?.map { it.stringOrNull() ?: throw ClientError(400, "$what must be a list of text") }
            ?: throw ClientError(400, "$what must be a list of text")
    }

    /** The page's English must stay within twice the translate limit (the text and its translation). */
    fun checkTranslationSize(sentences: List<String>, translations: List<String>) {
        val size = (sentences + translations).sumOf { it.codePointLength() }
        if (size > limits.translateChars * 2) throw tooLarge("translation", size, limits.translateChars * 2)
    }

    /** The pages of a PDF: each page's embedded text, null when it has none. */
    fun pdfPages(raw: String): List<String?> {
        val parsed = try {
            Json.parseToJsonElement(raw)
        } catch (e: SerializationException) {
            throw ClientError(400, "pages must be a JSON list")
        }
        val items = (parsed as? JsonArray)?.takeIf { it.isNotEmpty() } ?: throw ClientError(400, "pages must be a non-empty JSON list")
        if (items.size > limits.textPages) throw tooLarge("PDF", items.size, limits.textPages, "pages")
        return items.map { item ->
            when {
                item is JsonNull -> null
                item.stringOrNull() == null -> throw ClientError(400, "each page must be text or null")
                else -> checkNotNull(item.stringOrNull()).let {
                    if (it.codePointLength() > limits.textPageChars) throw tooLarge("a page", it.codePointLength(), limits.textPageChars)
                    it.takeIf { text -> text.trimSpace().isNotEmpty() }
                }
            }
        }
    }

    /** Where a page starts in a clip: a non-negative whole number of milliseconds, or null. */
    private fun startMs(raw: JsonElement?): Long? =
        if (raw == null || raw is JsonNull) {
            null
        } else {
            raw.longOrNull()?.takeIf { it >= 0 } ?: throw ClientError(400, "startMs must be a non-negative integer or null")
        }

    private fun List<SegmentDraft>.requireDistinctPages() = also {
        if (map { it.pageId }.toSet().size != size) throw ClientError(400, "a page appears twice in segments")
    }

}

private const val IMAGE_FIELD = "image"

/**
 * Every photo of the form's `image` field, in order: at most [maxCount], each a JPEG, PNG or WebP of
 * at most [maxBytes]. All are checked before any is used, so one bad photo refuses the request (a
 * 400, before any AI call or storage). Matches `_helpers.read_photos`.
 */
internal fun readPhotos(form: MultipartForm, maxCount: Int, maxBytes: Long): List<Upload> {
    val uploads = form.files(IMAGE_FIELD)
    if (uploads.isEmpty()) throw ClientError(400, "$IMAGE_FIELD file is required")
    if (uploads.size > maxCount) throw tooLarge("photos", uploads.size, maxCount, "photos")
    return uploads.map { checkedUpload(it, maxBytes, "photo", ::sniffImage, "each photo must be a JPEG, PNG or WebP image") }
}

/** The file's type is sniffed from its bytes, never taken from the client. */
internal fun checkedUpload(bytes: ByteArray?, limit: Long, what: String, sniff: (ByteArray) -> FileType?, bad: String): Upload {
    if (bytes == null) throw ClientError(400, "$what file is required")
    if (bytes.size > limit) throw tooLarge(what, bytes.size, limit.toInt(), "bytes")
    return Upload(bytes, sniff(bytes) ?: throw ClientError(400, bad))
}
