package com.ianhuntisaak.defs.core.db

/** The database failed (the SQLite driver raised). Routes answer it with 500 `{"error": "Storage error"}`. */
class StorageError(cause: Throwable) : Exception("Storage error: ${cause.message}", cause)

/**
 * Turns the SQLite driver's exception into [StorageError]; the host supplies it. The driver's
 * exception has no name `:core` can use on every platform: `androidx.sqlite.SQLiteException` is a
 * class on the JVM but only an alias of `android.database.SQLException` on Android, so a reference
 * to it compiled into `:core` fails to load on the phone.
 */
interface DriverErrors {
    fun <T> translate(block: () -> T): T
}
