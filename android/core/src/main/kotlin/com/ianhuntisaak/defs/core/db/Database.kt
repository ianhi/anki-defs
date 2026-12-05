package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.driver.bundled.BundledSQLiteDriver
import com.ianhuntisaak.defs.core.shared.AssetSource
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * The session database: one SQLite connection behind a [Mutex]. Replaces `session._get_db`, whose
 * connection per thread has no equivalent here because coroutines hop threads.
 *
 * Threading contract: [read] and [write] run one at a time, whatever thread or coroutine calls
 * them, on [dispatcher] (blocking I/O stays off the caller's dispatcher). A [write] block runs in
 * one transaction, so a multi-statement write is atomic and no other request's commit can end
 * it. The blocks are not reentrant: calling [read] or [write] from inside one deadlocks. The
 * connection is only valid inside a block; never keep it.
 */
class Database private constructor(
    private val connection: SQLiteConnection,
    private val dispatcher: CoroutineDispatcher,
    private val driverErrors: DriverErrors,
) : AutoCloseable {
    private val lock = Mutex()

    /** Runs [block] with the connection while holding the lock; it must not write. A driver failure is a [StorageError]. */
    suspend fun <T> read(block: (SQLiteConnection) -> T): T =
        lock.withLock { withContext(dispatcher) { driverErrors.translate { block(connection) } } }

    /** Runs [block] in one transaction while holding the lock; an exception rolls it back. A driver failure is a [StorageError]. */
    suspend fun <T> write(block: (SQLiteConnection) -> T): T =
        lock.withLock { withContext(dispatcher) { driverErrors.translate { connection.inTransaction(block) } } }

    override fun close() = connection.close()

    companion object {
        /** Schema files run on every open; each statement is idempotent. */
        private val SCHEMA_FILES = listOf("shared/schema/session.sql", "shared/schema/texts.sql")

        /**
         * Opens (creating if needed) the database at [path] (`":memory:"` for a private one) and
         * brings it to the shared schema read from [assets]. [driverErrors] turns the driver's
         * exceptions into [StorageError], here and in every later read and write.
         */
        suspend fun open(
            path: String,
            assets: AssetSource,
            driverErrors: DriverErrors,
            dispatcher: CoroutineDispatcher = Dispatchers.IO,
        ): Database = withContext(dispatcher) { driverErrors.translate { openConnection(path, assets) } }
            .let { Database(it, dispatcher, driverErrors) }

        private fun openConnection(path: String, assets: AssetSource): SQLiteConnection {
            val connection = BundledSQLiteDriver().open(path)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.query("PRAGMA journal_mode = WAL") { }
            for (file in SCHEMA_FILES) {
                val script = assets.read(file)?.decodeToString() ?: error("missing bundled schema $file")
                connection.inTransaction { conn -> sqlStatements(script).forEach { conn.execute(it) } }
            }
            return connection
        }
    }
}

private fun <T> SQLiteConnection.inTransaction(block: (SQLiteConnection) -> T): T {
    execute("BEGIN IMMEDIATE")
    var committed = false
    try {
        val result = block(this)
        execute("COMMIT")
        committed = true
        return result
    } finally {
        if (!committed) execute("ROLLBACK")
    }
}
