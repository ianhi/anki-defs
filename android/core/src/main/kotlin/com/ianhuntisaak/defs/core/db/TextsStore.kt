package com.ianhuntisaak.defs.core.db

import com.ianhuntisaak.defs.core.reader.DEFAULT_PDF_TITLE
import com.ianhuntisaak.defs.core.reader.MarkState
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.PageTranslation
import com.ianhuntisaak.defs.core.reader.PdfMeta
import com.ianhuntisaak.defs.core.reader.Recording
import com.ianhuntisaak.defs.core.reader.RecordingKind
import com.ianhuntisaak.defs.core.reader.StoryLevel
import com.ianhuntisaak.defs.core.reader.StoryMeta
import com.ianhuntisaak.defs.core.reader.Text
import com.ianhuntisaak.defs.core.reader.TextHead
import com.ianhuntisaak.defs.core.reader.TextKind
import com.ianhuntisaak.defs.core.reader.TextPage
import com.ianhuntisaak.defs.core.reader.TextSummary
import com.ianhuntisaak.defs.core.reader.WordMark
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.server.tooLarge
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import java.io.IOException
import java.util.UUID
import kotlin.time.Clock

/** A new page; its [image] is stored together with the row that names it. */
class NewPage(val content: String?, val origin: PageOrigin, val image: Upload? = null)

/** A PDF's metadata and file for a new or adopting PDF Text. */
class NewPdf(val fileName: String, val textLayer: Boolean, val file: Upload)

/** A Text to create. The title follows the first page with content while [titleAuto] holds. */
class NewText(
    val language: String,
    val title: String,
    val kind: TextKind,
    val titleAuto: Boolean = false,
    val titleTranslation: String? = null,
    val story: StoryMeta? = null,
    val pdf: NewPdf? = null,
)

/** Where pages go among a Text's pages. */
sealed interface Placement {
    data object First : Placement
    data object Last : Placement
    data class After(val pageId: String) : Placement
}

/** A change to the page a Text remembers as shown last. */
sealed interface LastPageChange {
    data object Clear : LastPageChange
    data class Set(val pageId: String) : LastPageChange
}

/** One page a recording covers, as asked for; its revision is decided by the store. */
class SegmentDraft(val pageId: String, val startMs: Long? = null)

/** An unread page that has a photo, as the read job needs it. */
class UnreadImagePage(val pageId: String, val image: FileRef)

/**
 * The Reader's Texts, their pages, word marks and recordings, and the files they name (page
 * photos, PDFs, audio). Matches `texts_store.py` except its legacy-layout migrations, which have
 * no data to convert on Android.
 *
 * Every write runs in one transaction under [Database]'s lock. A write that stores uploaded
 * files saves them inside that same lock hold, and afterwards removes each file that no row
 * names: a failed or refused write leaves no orphan, a file never goes while a write that names
 * it is under way, and a file two Texts share stays until both let go. Safe to share.
 */
class TextsStore(
    private val db: Database,
    private val files: TextFiles,
    private val clock: Clock,
    private val newId: () -> String = { UUID.randomUUID().toString().replace("-", "") },
) {
    // --- Texts ---

    /** Library rows, most recently updated first. */
    suspend fun texts(): List<TextSummary> = db.read { conn ->
        conn.query(
            """SELECT t.id, t.language, t.title, t.kind, t.createdAt, t.updatedAt,
                 json_extract(t.meta, '$.story.level'),
                 (SELECT COUNT(*) FROM text_pages p WHERE p.textId = t.id),
                 (SELECT COUNT(content) FROM text_pages p WHERE p.textId = t.id),
                 (SELECT COUNT(*) FROM text_recordings r WHERE r.textId = t.id)
               FROM texts t ORDER BY t.updatedAt DESC, t.rowid DESC""",
        ) {
            TextSummary(
                id = it.getText(0),
                language = it.getText(1),
                title = it.getText(2),
                kind = requireNotNull(TextKind.fromWire(it.getText(3))) { "unknown text kind ${it.getText(3)}" },
                createdAt = it.getLong(4),
                updatedAt = it.getLong(5),
                level = if (it.isNull(6)) null else StoryLevel.valueOf(it.getText(6)),
                pageCount = it.getLong(7).toInt(),
                readPages = it.getLong(8).toInt(),
                recordingCount = it.getLong(9).toInt(),
            )
        }
    }

    /** A Text without its pages, marks and recordings. */
    suspend fun head(textId: String): TextHead? = db.read { it.headOf(textId) }

    suspend fun pageCount(textId: String): Int = db.read { it.pageCount(textId) }

    /** One Text with its pages (in order), marks and recordings. */
    suspend fun text(textId: String): Text? = db.read { it.textOf(textId) }

    /** Inserts a Text and its pages (stored images are saved with them); returns it whole. */
    suspend fun createText(draft: NewText, pages: List<NewPage>): Text = mutate {
        checkNotNull(conn.textOf(insertText(draft, pages))) { "text vanished after insert" }
    }

    /**
     * Names the Text (it stops following its first page) and/or sets the page shown last.
     * Returns the head, null when the Text is missing; [UnknownPage] for a page of another Text.
     */
    suspend fun updateText(textId: String, title: String? = null, lastPage: LastPageChange? = null): TextHead? = mutate {
        if (!conn.textExists(textId)) return@mutate null
        if (title != null) conn.execute("UPDATE texts SET title = ?, titleAuto = 0 WHERE id = ?", title, textId)
        when (lastPage) {
            null -> Unit
            LastPageChange.Clear -> conn.execute("UPDATE texts SET lastPageId = NULL WHERE id = ?", textId)
            is LastPageChange.Set -> {
                if (conn.pageOf(textId, lastPage.pageId) == null) throw UnknownPage(lastPage.pageId)
                conn.execute("UPDATE texts SET lastPageId = ? WHERE id = ?", lastPage.pageId, textId)
            }
        }
        touch(textId)
        conn.headOf(textId)
    }

    /** Deletes a Text with its pages, marks and recordings, and every file only it named. */
    suspend fun deleteText(textId: String): Boolean = mutate {
        val head = conn.headOf(textId) ?: return@mutate false
        conn.query("SELECT imageHash, imageMime FROM text_pages WHERE textId = ? AND imageHash IS NOT NULL", textId) {
            requireNotNull(FileType.fromMime(it.getText(1))).let { type -> FileRef(it.getText(0), type) }
        }.forEach { release(it) }
        conn.query("SELECT fileHash, mime FROM text_recordings WHERE textId = ?", textId) {
            requireNotNull(FileType.fromMime(it.getText(1))).let { type -> FileRef(it.getText(0), type) }
        }.forEach { release(it) }
        head.pdf?.takeIf { it.hasFile }?.let { release(FileRef(it.fileHash, FileType.Pdf)) }
        conn.execute("DELETE FROM texts WHERE id = ?", textId)
        true
    }

    // --- PDF Texts ---

    /** The PDF Text of the file with [fileHash] in [language] (head only). */
    suspend fun findPdfText(fileHash: String, language: String): TextHead? =
        db.read { it.pdfHeadOf(fileHash, language) }

    /**
     * Attaches [pdf] to a PDF Text that has no file. Sets the title (while it is the placeholder)
     * and the PDF fields, adds the pages the file has beyond the saved ones, and fills unread
     * pages with the embedded text. Does nothing for a missing Text.
     */
    suspend fun adoptPdfText(textId: String, title: String, pdf: NewPdf, pages: List<String?>) = mutate {
        adopt(textId, title, pdf, pages)
    }

    /**
     * Opens the PDF [pdf] in [language] as a Text: the Text already made from this file when
     * there is one (adopting the file if it has none), else a new one titled [title] with
     * [pages]. Find and create are one write, so the same file opened twice at once is one Text.
     */
    suspend fun openPdfText(language: String, title: String, pdf: NewPdf, pages: List<String?>): Text = mutate {
        val existing = conn.pdfHeadOf(fileHash(pdf.file.bytes), language)
        val id = when {
            existing == null -> insertText(
                NewText(language, title, TextKind.Pdf, pdf = pdf),
                pages.map { NewPage(it, PageOrigin.Pdf) },
            )
            existing.pdf?.hasFile == false -> existing.id.also { adopt(it, title, pdf, pages) }
            else -> existing.id
        }
        checkNotNull(conn.textOf(id)) { "text vanished after insert" }
    }

    private fun Mutation.adopt(textId: String, title: String, pdf: NewPdf, pages: List<String?>) {
        val head = conn.headOf(textId) ?: return
        val meta = TextMeta(head.titleTranslation, head.story, PdfMeta(pdf.fileName, save(pdf.file).hash, pdf.textLayer, true))
        conn.execute(
            "UPDATE texts SET title = ?, meta = ?, updatedAt = ? WHERE id = ?",
            if (head.title == DEFAULT_PDF_TITLE) title else head.title, Json.encodeToString(meta), now, textId,
        )
        val existing = conn.query("SELECT id FROM text_pages WHERE textId = ? ORDER BY ord", textId) { it.getText(0) }
        val extra = pages.drop(existing.size)
        insertPages(textId, extra.map { NewPage(it, PageOrigin.Pdf) }, extra.indices.map { (existing.size + it).toDouble() })
        existing.zip(pages).forEach { (pageId, content) ->
            if (content != null) {
                conn.execute(
                    "UPDATE text_pages SET content = ?, revision = revision + 1 WHERE id = ? AND content IS NULL",
                    content, pageId,
                )
            }
        }
    }

    // --- Pages ---

    suspend fun page(textId: String, pageId: String): TextPage? = db.read { it.pageOf(textId, pageId) }

    /** The page's photo, if it has one. */
    suspend fun pageImage(textId: String, pageId: String): FileRef? = db.read { it.pageImage(textId, pageId) }

    /**
     * Inserts pages (saving their images); returns them. [UnknownPage] for an unknown Text or `After`
     * page; a 400 [ClientError] when the Text would then have more than [maxPages] pages. The count and
     * the insert are one write, so two adds cannot both pass the cap.
     */
    suspend fun addPages(
        textId: String,
        pages: List<NewPage>,
        placement: Placement = Placement.Last,
        maxPages: Int = Int.MAX_VALUE,
    ): List<TextPage> = mutate {
        if (!conn.textExists(textId)) throw UnknownPage(textId)
        val total = conn.pageCount(textId) + pages.size
        if (total > maxPages) throw tooLarge("text", total, maxPages, "pages")
        val ids = insertPages(textId, pages, slots(textId, placement, pages.size))
        refreshAutoTitle(textId)
        touch(textId)
        conn.pagesOf(textId, ids)
    }

    /**
     * Edits a page's [content] and/or moves it to [move]. Returns the page, null when it is
     * missing; [UnknownPage] when [move] names a page that is not another page of the Text.
     */
    suspend fun updatePage(textId: String, pageId: String, content: String? = null, move: Placement? = null): TextPage? = mutate {
        val row = conn.pageRecord(textId, pageId) ?: return@mutate null
        if (move != null) {
            if (move == Placement.After(pageId)) throw UnknownPage(pageId)
            val (slot) = slots(textId, move, 1, excluding = pageId)
            conn.execute("UPDATE text_pages SET ord = ? WHERE id = ?", slot, pageId)
        }
        if (content != null && content != row.content) {
            conn.execute("UPDATE text_pages SET content = ?, revision = revision + 1 WHERE id = ?", content, pageId)
        }
        refreshAutoTitle(textId)
        touch(textId)
        conn.pageOf(textId, pageId)
    }

    /**
     * Stores the content the read job got for a page, and the title the reader suggested, only
     * while the page is still unread and still has the photo that was read ([image]; a retake
     * during the read keeps the new photo unread). True when it was stored.
     */
    suspend fun saveReadContent(textId: String, pageId: String, image: FileRef, content: String, titleHint: String?): Boolean = mutate {
        conn.execute(
            """UPDATE text_pages SET content = ?, titleHint = ?, revision = revision + 1
               WHERE id = ? AND textId = ? AND content IS NULL AND imageHash = ?""",
            content, titleHint, pageId, textId, image.hash,
        )
        (conn.changes() > 0).also {
            if (it) {
                refreshAutoTitle(textId)
                touch(textId)
            }
        }
    }

    /**
     * Attaches a photo to a page; [clearContent] makes the page unread again (a retake). With
     * [requireUnread] a page that already has content is a 400 [ClientError], checked in the same
     * write (a read job may fill the page meanwhile). Null when the page is missing.
     */
    suspend fun setPageImage(
        textId: String,
        pageId: String,
        image: Upload,
        clearContent: Boolean,
        requireUnread: Boolean = false,
    ): TextPage? = mutate {
        val row = conn.pageRecord(textId, pageId) ?: return@mutate null
        if (requireUnread && row.content != null) throw ClientError(400, "This page is already read")
        val saved = save(image)
        conn.execute("UPDATE text_pages SET imageHash = ?, imageMime = ? WHERE id = ?", saved.hash, saved.type.mime, pageId)
        if (clearContent && row.content != null) {
            conn.execute(
                "UPDATE text_pages SET content = NULL, titleHint = NULL, revision = revision + 1 WHERE id = ?",
                pageId,
            )
            refreshAutoTitle(textId)
        }
        touch(textId)
        release(row.image)
        conn.pageOf(textId, pageId)
    }

    /**
     * Keeps a page's English for page [revision], the one that was translated: a 409
     * [ClientError] when the page has changed since. Null when the page is missing.
     */
    suspend fun saveTranslation(textId: String, pageId: String, revision: Int, translation: PageTranslation): TextPage? = mutate {
        val row = conn.pageRecord(textId, pageId) ?: return@mutate null
        if (row.revision != revision) throw ClientError(409, "The page changed while it was translated")
        conn.execute(
            "UPDATE text_pages SET translation = ? WHERE id = ?",
            Json.encodeToString(StoredTranslation(revision, translation.sentences, translation.translations)), pageId,
        )
        conn.pageOf(textId, pageId)
    }

    /**
     * Deletes a page; its recording segments go with it, the recordings stay. A Text keeps at
     * least one page: a 400 [ClientError] for its last. False when the page is missing.
     */
    suspend fun deletePage(textId: String, pageId: String): Boolean = mutate {
        val row = conn.pageRecord(textId, pageId) ?: return@mutate false
        if (conn.pageCount(textId) <= 1) throw ClientError(400, "A text keeps at least one page; delete the text instead")
        conn.execute("DELETE FROM text_pages WHERE id = ?", pageId)
        conn.execute("UPDATE texts SET lastPageId = NULL WHERE id = ? AND lastPageId = ?", textId, pageId)
        refreshAutoTitle(textId)
        touch(textId)
        release(row.image)
        true
    }

    /** The unread pages that have a photo, in reading order. */
    suspend fun unreadImagePages(textId: String): List<UnreadImagePage> = db.read { conn ->
        conn.query(
            """SELECT id, imageHash, imageMime FROM text_pages
               WHERE textId = ? AND content IS NULL AND imageHash IS NOT NULL ORDER BY ord""",
            textId,
        ) { UnreadImagePage(it.getText(0), FileRef(it.getText(1), requireNotNull(FileType.fromMime(it.getText(2))))) }
    }

    // --- Marks ---

    /** Marks a word; a mark only upgrades (looked up, then added). Returns the mark as stored, null when the Text is missing. */
    suspend fun putMark(textId: String, surface: String, state: MarkState): WordMark? = mutate {
        if (!conn.textExists(textId)) return@mutate null
        val current = conn.queryOne("SELECT state FROM text_marks WHERE textId = ? AND surface = ?", textId, surface) {
            markState(it.getText(0))
        }
        if (current != null && state <= current) return@mutate WordMark(surface, current)
        conn.execute(
            "INSERT OR REPLACE INTO text_marks (textId, surface, state, updatedAt) VALUES (?, ?, ?, ?)",
            textId, surface, state.wire, now,
        )
        WordMark(surface, state)
    }

    // --- Recordings ---

    /** Saves a recording and its [file]; null when the Text is missing, [UnknownPage] for a page not in it. */
    suspend fun addRecording(
        textId: String,
        kind: RecordingKind,
        label: String,
        file: Upload,
        durationMs: Long,
        segments: List<SegmentDraft>,
    ): Recording? = mutate {
        if (!conn.textExists(textId)) return@mutate null
        val id = newId()
        val saved = save(file)
        conn.execute(
            """INSERT INTO text_recordings (id, textId, kind, label, mime, durationMs, fileHash, createdAt)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            id, textId, kind.wire, label, saved.type.mime, durationMs, saved.hash, now,
        )
        writeSegments(textId, id, segments)
        touch(textId)
        conn.recordingsOf(textId, id).firstOrNull()
    }

    suspend fun recording(textId: String, recordingId: String): Recording? =
        db.read { it.recordingsOf(textId, recordingId).firstOrNull() }

    suspend fun recordingFile(textId: String, recordingId: String): FileRef? =
        db.read { it.recordingFile(textId, recordingId) }

    /** Renames a recording and/or replaces its segments; null when it is missing. */
    suspend fun updateRecording(
        textId: String,
        recordingId: String,
        label: String? = null,
        segments: List<SegmentDraft>? = null,
    ): Recording? = mutate {
        if (conn.recordingFile(textId, recordingId) == null) return@mutate null
        if (label != null) conn.execute("UPDATE text_recordings SET label = ? WHERE id = ?", label, recordingId)
        if (segments != null) writeSegments(textId, recordingId, segments)
        touch(textId)
        conn.recordingsOf(textId, recordingId).firstOrNull()
    }

    suspend fun deleteRecording(textId: String, recordingId: String): Boolean = mutate {
        val file = conn.recordingFile(textId, recordingId) ?: return@mutate false
        conn.execute("DELETE FROM text_recordings WHERE id = ?", recordingId)
        touch(textId)
        release(file)
        true
    }

    // --- Files ---

    /** The stored bytes of [ref]; a missing file is an [IOException]. */
    fun readFile(ref: FileRef): ByteArray = files.read(ref)

    /**
     * Removes the files no row names: what a crash between saving a file and its row, or a
     * failed removal, left behind. Safe at any time; it holds the database lock.
     */
    suspend fun removeUnreferencedFiles() = db.read { conn ->
        files.names().forEach { name ->
            val ref = fileRefOf(name)
            if (ref == null && !name.endsWith(TextFiles.TEMP_SUFFIX)) return@forEach
            if (ref == null || !conn.isFileInUse(ref.hash)) deleteQuietly { files.deleteNamed(name) }
        }
    }

    // --- Writes with files ---

    private suspend fun <T> mutate(block: Mutation.() -> T): T {
        val candidates = mutableSetOf<FileRef>()
        try {
            return db.write { conn -> Mutation(conn, files, candidates, clock.now().toEpochMilliseconds(), newId).block() }
        } finally {
            // Also after a failure or cancellation: files this write saved must not stay orphaned.
            withContext(NonCancellable) { removeUnused(candidates) }
        }
    }

    private suspend fun removeUnused(candidates: Set<FileRef>) {
        if (candidates.isEmpty()) return
        db.read { conn ->
            candidates.filterNot { conn.isFileInUse(it.hash) }.forEach { deleteQuietly { files.delete(it) } }
        }
    }

    // A file that cannot be removed is no loss: no row names it, and `removeUnreferencedFiles` retries.
    private inline fun deleteQuietly(delete: () -> Unit) {
        try {
            delete()
        } catch (_: IOException) {
            // left for the next sweep
        }
    }
}
