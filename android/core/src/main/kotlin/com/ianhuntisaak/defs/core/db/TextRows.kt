package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteStatement
import com.ianhuntisaak.defs.core.reader.MarkState
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.PageTranslation
import com.ianhuntisaak.defs.core.reader.PdfMeta
import com.ianhuntisaak.defs.core.reader.Recording
import com.ianhuntisaak.defs.core.reader.RecordingKind
import com.ianhuntisaak.defs.core.reader.RecordingSegment
import com.ianhuntisaak.defs.core.reader.StoryMeta
import com.ianhuntisaak.defs.core.reader.Text
import com.ianhuntisaak.defs.core.reader.TextHead
import com.ianhuntisaak.defs.core.reader.TextKind
import com.ianhuntisaak.defs.core.reader.TextPage
import com.ianhuntisaak.defs.core.reader.UNTITLED
import com.ianhuntisaak.defs.core.reader.WordMark
import com.ianhuntisaak.defs.core.reader.autoTitle
import com.ianhuntisaak.defs.core.server.ClientError
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

// The SQL behind `TextsStore`: row mappers and the statements shared by several operations.
// Matches the private helpers of `texts_store.py`.

/** A page id that is not a page of the Text: a 400 for the request that named it. */
class UnknownPage(pageId: String) : ClientError(400, "not a page of this text: $pageId")

/** The `meta` column: the fields only one kind has. Absent ones are left out of the JSON. */
@Serializable
internal data class TextMeta(
    val titleTranslation: String? = null,
    val story: StoryMeta? = null,
    val pdf: PdfMeta? = null,
)

/** The `translation` column; it is only shown while [revision] is the page's current one. */
@Serializable
internal data class StoredTranslation(val revision: Int, val sentences: List<String>, val translations: List<String>)

private val rowJson = Json { ignoreUnknownKeys = true }

/** Below this gap between neighbors, a Text's pages are renumbered 0..n-1 before inserting. */
private const val MIN_ORD_GAP = 1e-6

private fun SQLiteStatement.textOrNull(index: Int): String? = if (isNull(index)) null else getText(index)

/** A connection inside one `TextsStore` write, with the files that write saved or let go of. */
internal class Mutation(
    val conn: SQLiteConnection,
    private val files: TextFiles,
    /** Files that may now be unreferenced: removed after the write if no row names them. */
    private val candidates: MutableSet<FileRef>,
    val now: Long,
    val newId: () -> String,
) {
    fun save(upload: Upload): FileRef = files.save(upload).also { candidates += it }

    fun release(ref: FileRef?) {
        if (ref != null) candidates += ref
    }
}

// --- Reading shapes ---

internal fun SQLiteConnection.textExists(textId: String): Boolean =
    queryOne("SELECT 1 FROM texts WHERE id = ?", textId) { true } ?: false

internal fun SQLiteConnection.pageCount(textId: String): Int =
    queryOne("SELECT COUNT(*) FROM text_pages WHERE textId = ?", textId) { it.getLong(0).toInt() } ?: 0

private const val PAGE_COLUMNS = "id, content, origin, revision, imageHash, translation"

private fun pageRow(s: SQLiteStatement) = TextPage(
    id = s.getText(0),
    content = s.textOrNull(1),
    origin = requireNotNull(PageOrigin.fromWire(s.getText(2))) { "unknown page origin ${s.getText(2)}" },
    revision = s.getLong(3).toInt(),
    hasImage = !s.isNull(4),
    translation = s.textOrNull(5)?.let { rowJson.decodeFromString<StoredTranslation>(it) }
        ?.takeIf { it.revision == s.getLong(3).toInt() }
        ?.let { PageTranslation(it.sentences, it.translations) },
)

/** A Text's pages in order, or only [ids] (still in order). */
internal fun SQLiteConnection.pagesOf(textId: String, ids: Collection<String>? = null): List<TextPage> =
    query("SELECT $PAGE_COLUMNS FROM text_pages WHERE textId = ? ORDER BY ord", textId, row = ::pageRow)
        .filter { ids == null || it.id in ids }

internal fun SQLiteConnection.pageOf(textId: String, pageId: String): TextPage? =
    queryOne("SELECT $PAGE_COLUMNS FROM text_pages WHERE id = ? AND textId = ?", pageId, textId, row = ::pageRow)

/** The stored columns of one page that writes need. */
internal class PageRecord(
    val content: String?,
    val revision: Int,
    val image: FileRef?,
)

internal fun SQLiteConnection.pageRecord(textId: String, pageId: String): PageRecord? =
    queryOne(
        "SELECT content, revision, imageHash, imageMime FROM text_pages WHERE id = ? AND textId = ?",
        pageId, textId,
    ) { PageRecord(it.textOrNull(0), it.getLong(1).toInt(), fileRef(it, 2, 3)) }

private fun fileRef(s: SQLiteStatement, hashIndex: Int, mimeIndex: Int): FileRef? {
    val hash = s.textOrNull(hashIndex) ?: return null
    val mime = s.getText(mimeIndex)
    return FileRef(hash, requireNotNull(FileType.fromMime(mime)) { "unknown stored media type $mime" })
}

internal fun SQLiteConnection.pageImage(textId: String, pageId: String): FileRef? =
    queryOne(
        "SELECT imageHash, imageMime FROM text_pages WHERE id = ? AND textId = ?",
        pageId, textId,
    ) { fileRef(it, 0, 1) }

private const val HEAD_COLUMNS = "id, language, title, kind, lastPageId, createdAt, updatedAt, meta"

private fun headRow(s: SQLiteStatement): TextHead {
    val meta = rowJson.decodeFromString<TextMeta>(s.getText(7))
    return TextHead(
        id = s.getText(0),
        language = s.getText(1),
        title = s.getText(2),
        kind = requireNotNull(TextKind.fromWire(s.getText(3))) { "unknown text kind ${s.getText(3)}" },
        lastPageId = s.textOrNull(4),
        createdAt = s.getLong(5),
        updatedAt = s.getLong(6),
        titleTranslation = meta.titleTranslation,
        story = meta.story,
        pdf = meta.pdf,
    )
}

internal fun SQLiteConnection.headOf(textId: String): TextHead? =
    queryOne("SELECT $HEAD_COLUMNS FROM texts WHERE id = ?", textId, row = ::headRow)

internal fun SQLiteConnection.pdfHeadOf(fileHash: String, language: String): TextHead? =
    queryOne(
        """SELECT $HEAD_COLUMNS FROM texts WHERE kind = 'pdf' AND language = ?
           AND json_extract(meta, '$.pdf.fileHash') = ? ORDER BY rowid LIMIT 1""",
        language, fileHash, row = ::headRow,
    )

internal fun SQLiteConnection.textOf(textId: String): Text? {
    val head = headOf(textId) ?: return null
    return Text(
        head = head,
        pages = pagesOf(textId),
        marks = query(
            "SELECT surface, state FROM text_marks WHERE textId = ? ORDER BY updatedAt, rowid",
            textId,
        ) { WordMark(it.getText(0), markState(it.getText(1))) },
        recordings = recordingsOf(textId),
    )
}

internal fun markState(wire: String): MarkState =
    requireNotNull(MarkState.fromWire(wire)) { "unknown mark state $wire" }

/** A Text's recordings (or the one [recordingId]) with their segments: two queries. */
internal fun SQLiteConnection.recordingsOf(textId: String, recordingId: String? = null): List<Recording> {
    val only = if (recordingId == null) "" else " AND r.id = ?"
    val args = listOfNotNull(textId, recordingId).toTypedArray()
    val segments = query(
        """SELECT s.recordingId, s.pageId, s.pageRevision, s.startMs
           FROM text_recording_segments s JOIN text_recordings r ON r.id = s.recordingId
           WHERE r.textId = ?$only ORDER BY s.recordingId, s.ord""",
        *args,
    ) {
        it.getText(0) to RecordingSegment(
            pageId = it.getText(1),
            pageRevision = it.getLong(2).toInt(),
            startMs = if (it.isNull(3)) null else it.getLong(3),
        )
    }.groupBy({ it.first }, { it.second })
    return query(
        """SELECT id, kind, label, mime, durationMs, createdAt FROM text_recordings r
           WHERE r.textId = ?$only ORDER BY createdAt, rowid""",
        *args,
    ) {
        Recording(
            id = it.getText(0),
            kind = requireNotNull(RecordingKind.fromWire(it.getText(1))) { "unknown recording kind ${it.getText(1)}" },
            label = it.getText(2),
            mime = it.getText(3),
            durationMs = it.getLong(4),
            segments = segments[it.getText(0)].orEmpty(),
            createdAt = it.getLong(5),
        )
    }
}

internal fun SQLiteConnection.recordingFile(textId: String, recordingId: String): FileRef? =
    queryOne(
        "SELECT fileHash, mime FROM text_recordings WHERE id = ? AND textId = ?",
        recordingId, textId,
    ) { fileRef(it, 0, 1) }

/** True when a page image, a recording or a PDF Text still names the file with [hash]. */
internal fun SQLiteConnection.isFileInUse(hash: String): Boolean =
    queryOne(
        """SELECT EXISTS(SELECT 1 FROM text_pages WHERE imageHash = ?1)
              OR EXISTS(SELECT 1 FROM text_recordings WHERE fileHash = ?1)
              OR EXISTS(SELECT 1 FROM texts WHERE kind = 'pdf' AND json_extract(meta, '$.pdf.fileHash') = ?1)""",
        hash,
    ) { it.getLong(0) != 0L } ?: false

// --- Writing shapes ---

/** What a page to insert holds: [image] is saved with the write that inserts the page. */
internal fun Mutation.insertPages(
    textId: String,
    pages: List<NewPage>,
    ords: List<Double>,
): List<String> = pages.zip(ords).map { (page, ord) ->
    val image = page.image?.let(::save)
    val id = newId()
    conn.execute(
        """INSERT INTO text_pages (id, textId, ord, content, origin, imageHash, imageMime, createdAt)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        id, textId, ord, page.content, page.origin.wire, image?.hash, image?.type?.mime, now,
    )
    id
}

internal fun Mutation.insertText(draft: NewText, pages: List<NewPage>): String {
    val id = newId()
    val pdf = draft.pdf?.let { PdfMeta(it.fileName, save(it.file).hash, it.textLayer, hasFile = true) }
    val meta = TextMeta(draft.titleTranslation, draft.story, pdf)
    conn.execute(
        """INSERT INTO texts (id, language, title, titleAuto, kind, meta, lastPageId, createdAt, updatedAt)
           VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
        id, draft.language, draft.title, if (draft.titleAuto) 1 else 0, draft.kind.wire,
        Json.encodeToString(meta), now, now,
    )
    insertPages(id, pages, pages.indices.map { it.toDouble() })
    if (draft.titleAuto) refreshAutoTitle(id)
    return id
}

internal fun Mutation.touch(textId: String) =
    conn.execute("UPDATE texts SET updatedAt = ? WHERE id = ?", now, textId)

/** The first page with content names an auto-titled Text: its suggested title, else a short one from its text. */
internal fun Mutation.refreshAutoTitle(textId: String) {
    val title = conn.queryOne(
        "SELECT content, titleHint FROM text_pages WHERE textId = ? AND content IS NOT NULL ORDER BY ord LIMIT 1",
        textId,
    ) { it.textOrNull(1)?.takeIf(String::isNotEmpty) ?: autoTitle(it.getText(0)) } ?: UNTITLED
    conn.execute("UPDATE texts SET title = ? WHERE id = ? AND titleAuto = 1", title, textId)
}

private class PageOrd(val id: String, val ord: Double)

private fun SQLiteConnection.ordsOf(textId: String, excluding: String?): List<PageOrd> =
    query("SELECT id, ord FROM text_pages WHERE textId = ? ORDER BY ord", textId) { PageOrd(it.getText(0), it.getDouble(1)) }
        .filter { it.id != excluding }

/**
 * Sort keys for [count] pages placed at [placement] among the Text's pages (without [excluding],
 * a page being moved). Squeezes between neighbors; renumbers the Text's pages when the gap is
 * too small. Throws [UnknownPage] when the placement names a page that is not there.
 */
internal fun Mutation.slots(
    textId: String,
    placement: Placement,
    count: Int,
    excluding: String? = null,
): List<Double> {
    val order = conn.ordsOf(textId, excluding)
    val before = when (placement) {
        Placement.Last -> return List(count) { (order.lastOrNull()?.ord ?: -1.0) + it + 1 }
        Placement.First -> -1
        is Placement.After -> order.indexOfFirst { it.id == placement.pageId }
            .also { if (it < 0) throw UnknownPage(placement.pageId) }
    }
    val low = order.getOrNull(before)?.ord
    val high = order.getOrNull(before + 1)?.ord
    return when {
        low == null && high == null -> List(count) { it.toDouble() }
        high == null -> List(count) { checkNotNull(low) + it + 1 }
        low == null -> List(count) { high - count + it }
        (high - low) / (count + 1) < MIN_ORD_GAP -> {
            order.forEachIndexed { n, page -> conn.execute("UPDATE text_pages SET ord = ? WHERE id = ?", n.toDouble(), page.id) }
            slots(textId, placement, count, excluding)
        }
        else -> List(count) { low + (high - low) / (count + 1) * (it + 1) }
    }
}

/**
 * Replaces a recording's segments. A page that was already a segment keeps its `pageRevision`;
 * a new one takes the page's current revision. Throws [UnknownPage] for a page not in the Text.
 */
internal fun Mutation.writeSegments(textId: String, recordingId: String, segments: List<SegmentDraft>) {
    val kept = conn.query(
        "SELECT pageId, pageRevision FROM text_recording_segments WHERE recordingId = ?", recordingId,
    ) { it.getText(0) to it.getLong(1).toInt() }.toMap()
    val current = conn.query("SELECT id, revision FROM text_pages WHERE textId = ?", textId) {
        it.getText(0) to it.getLong(1).toInt()
    }.toMap()
    val revisions = segments.map { segment ->
        val revision = current[segment.pageId] ?: throw UnknownPage(segment.pageId)
        kept[segment.pageId] ?: revision
    }
    conn.execute("DELETE FROM text_recording_segments WHERE recordingId = ?", recordingId)
    segments.forEachIndexed { n, segment ->
        conn.execute(
            "INSERT INTO text_recording_segments (recordingId, pageId, ord, pageRevision, startMs) VALUES (?, ?, ?, ?, ?)",
            recordingId, segment.pageId, n, revisions[n], segment.startMs,
        )
    }
}
