package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteStatement

// The few statement helpers the repositories share. SQL stays plain text so the schema is the
// one in `shared/schema/*.sql`; rows are mapped to typed classes at the call site.

private fun SQLiteStatement.bind(args: Array<out Any?>) {
    args.forEachIndexed { i, arg ->
        val index = i + 1
        when (arg) {
            null -> bindNull(index)
            is String -> bindText(index, arg)
            is Long -> bindLong(index, arg)
            is Int -> bindLong(index, arg.toLong())
            is Double -> bindDouble(index, arg)
            else -> throw IllegalArgumentException("cannot bind ${arg::class.simpleName}")
        }
    }
}

/** Runs one statement that returns no rows of interest. */
internal fun SQLiteConnection.execute(sql: String, vararg args: Any?) {
    prepare(sql).use { statement ->
        statement.bind(args)
        statement.step()
    }
}

/** Runs [sql] and maps every result row with [row]. */
internal fun <T> SQLiteConnection.query(sql: String, vararg args: Any?, row: (SQLiteStatement) -> T): List<T> =
    prepare(sql).use { statement ->
        statement.bind(args)
        buildList {
            while (statement.step()) add(row(statement))
        }
    }

/** The first row of [sql], or null when there is none. */
internal fun <T> SQLiteConnection.queryOne(sql: String, vararg args: Any?, row: (SQLiteStatement) -> T): T? =
    query(sql, *args, row = row).firstOrNull()

/** Rows changed by the last INSERT, UPDATE or DELETE on this connection. */
internal fun SQLiteConnection.changes(): Int =
    queryOne("SELECT changes()") { it.getLong(0).toInt() } ?: 0

/** Splits a DDL script into statements (the driver prepares one at a time); `--` lines are comments. */
internal fun sqlStatements(script: String): List<String> =
    script.lineSequence()
        .filterNot { it.trimStart().startsWith("--") }
        .joinToString("\n")
        .split(';')
        .map(String::trim)
        .filter(String::isNotEmpty)
