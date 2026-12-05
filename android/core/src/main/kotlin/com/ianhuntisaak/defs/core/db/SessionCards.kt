package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteStatement
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.serialization.Serializable

/** A card added to Anki in this app; `GET /api/session` lists them. */
@Serializable
data class SessionCard(
    val id: String,
    val word: String,
    val definition: String,
    val nativeDefinition: String = "",
    val exampleSentence: String = "",
    val sentenceTranslation: String = "",
    val createdAt: Long,
    val noteId: Long,
    val deckName: String,
    val modelName: String,
)

/** A previewed card waiting to be added to Anki; it becomes a [SessionCard] once it has a note id. */
@Serializable
data class PendingCard(
    val id: String,
    val word: String,
    val definition: String,
    val nativeDefinition: String = "",
    val exampleSentence: String = "",
    val sentenceTranslation: String = "",
    val createdAt: Long,
    val deckName: String,
    val modelName: String,
) {
    fun promote(noteId: Long): SessionCard = SessionCard(
        id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation,
        createdAt, noteId, deckName, modelName,
    )
}

/** Matches `session.get_state`. */
@Serializable
data class SessionState(val cards: List<SessionCard>, val pendingQueue: List<PendingCard>)

/** One page of history search: [items] newest first and the [total] matches without paging. */
@Serializable
data class HistoryPage(val items: List<SessionCard>, val total: Int)

/**
 * Cards added in this session, the pending queue and the history search over cards. Matches the
 * card, pending and history functions of `session.py`. Safe to share: every call goes through
 * [Database]'s lock.
 */
class SessionCards(private val db: Database) {
    suspend fun state(): SessionState = db.read { conn ->
        SessionState(
            cards = conn.query("SELECT $CARD_COLUMNS FROM cards ORDER BY createdAt", row = ::cardRow),
            pendingQueue = conn.query("SELECT $PENDING_COLUMNS FROM pending ORDER BY createdAt", row = ::pendingRow),
        )
    }

    /** Adds [card], replacing one with the same id. */
    suspend fun add(card: SessionCard) = db.write { it.insertCard(card) }

    /** True when a card was removed. */
    suspend fun remove(id: String): Boolean = db.write { conn ->
        conn.execute("DELETE FROM cards WHERE id = ?", id)
        conn.changes() > 0
    }

    /** Adds [card] to the queue, replacing one with the same id. */
    suspend fun addPending(card: PendingCard) = db.write { it.insertPending(card) }

    /** True when a pending card was removed. */
    suspend fun removePending(id: String): Boolean = db.write { conn ->
        conn.execute("DELETE FROM pending WHERE id = ?", id)
        conn.changes() > 0
    }

    /** Moves a pending card to the cards in one transaction; null when it is not pending. */
    suspend fun promote(pendingId: String, noteId: Long): SessionCard? = db.write { conn ->
        val pending = conn.queryOne("SELECT $PENDING_COLUMNS FROM pending WHERE id = ?", pendingId, row = ::pendingRow)
            ?: return@write null
        conn.execute("DELETE FROM pending WHERE id = ?", pendingId)
        pending.promote(noteId).also(conn::insertCard)
    }

    /** Empties the cards and the queue. */
    suspend fun clearAll() = db.write { conn ->
        conn.execute("DELETE FROM cards")
        conn.execute("DELETE FROM pending")
    }

    /**
     * Cards whose word, definitions or translation contain [query] (all cards when it is blank),
     * newest first. As in Python, `%` and `_` in [query] act as `LIKE` wildcards.
     */
    suspend fun searchHistory(query: String?, limit: Int = 50, offset: Int = 0): HistoryPage = db.read { conn ->
        val term = query?.let(String::trimSpace)?.takeIf { it.isNotEmpty() }
        val where = if (term == null) "" else "WHERE $MATCHES_TERM"
        val args = listOfNotNull(term?.let { "%$it%" }).toTypedArray()
        HistoryPage(
            items = conn.query(
                "SELECT $CARD_COLUMNS FROM cards $where ORDER BY createdAt DESC LIMIT ? OFFSET ?",
                *args, limit, offset, row = ::cardRow,
            ),
            total = conn.queryOne("SELECT COUNT(*) FROM cards $where", *args) { it.getLong(0).toInt() } ?: 0,
        )
    }
}

private const val CARD_COLUMNS =
    "id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation, createdAt, noteId, deckName, modelName"
private const val PENDING_COLUMNS =
    "id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation, createdAt, deckName, modelName"

// ?1 is the one LIKE pattern, used four times.
private const val MATCHES_TERM =
    "word LIKE ?1 OR definition LIKE ?1 OR nativeDefinition LIKE ?1 OR sentenceTranslation LIKE ?1"

private fun SQLiteConnection.insertCard(card: SessionCard) = execute(
    "INSERT OR REPLACE INTO cards ($CARD_COLUMNS) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
    card.id, card.word, card.definition, card.nativeDefinition, card.exampleSentence,
    card.sentenceTranslation, card.createdAt, card.noteId, card.deckName, card.modelName,
)

private fun SQLiteConnection.insertPending(card: PendingCard) = execute(
    "INSERT OR REPLACE INTO pending ($PENDING_COLUMNS) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
    card.id, card.word, card.definition, card.nativeDefinition, card.exampleSentence,
    card.sentenceTranslation, card.createdAt, card.deckName, card.modelName,
)

private fun cardRow(s: SQLiteStatement) = SessionCard(
    id = s.getText(0), word = s.getText(1), definition = s.getText(2), nativeDefinition = s.getText(3),
    exampleSentence = s.getText(4), sentenceTranslation = s.getText(5), createdAt = s.getLong(6),
    noteId = s.getLong(7), deckName = s.getText(8), modelName = s.getText(9),
)

private fun pendingRow(s: SQLiteStatement) = PendingCard(
    id = s.getText(0), word = s.getText(1), definition = s.getText(2), nativeDefinition = s.getText(3),
    exampleSentence = s.getText(4), sentenceTranslation = s.getText(5), createdAt = s.getLong(6),
    deckName = s.getText(7), modelName = s.getText(8),
)
