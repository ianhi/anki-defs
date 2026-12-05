package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteException

/** [DriverErrors] for the JVM tests, where the driver raises `androidx.sqlite.SQLiteException`. */
object JvmDriverErrors : DriverErrors {
    override fun <T> translate(block: () -> T): T =
        try {
            block()
        } catch (e: SQLiteException) {
            throw StorageError(e)
        }
}
