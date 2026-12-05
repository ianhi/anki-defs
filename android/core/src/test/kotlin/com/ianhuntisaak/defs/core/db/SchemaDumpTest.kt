package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals

/**
 * A fresh database has exactly the schema Python produces (`shared/conformance/schema/fresh-db.json`;
 * format in `shared/DOCS/conformance.md`, "Schema dump").
 */
class SchemaDumpTest {
    private val shared = File(System.getProperty("defs.sharedDir"))

    @Test
    fun freshDatabaseMatchesThePythonDump() = runTest {
        val expected = Json.parseToJsonElement(File(shared, "conformance/schema/fresh-db.json").readText())
        Database.open(":memory:", DirectoryAssetSource(shared.parentFile), JvmDriverErrors).use { db ->
            assertEquals(expected, db.read(::dump))
        }
    }

    @Test
    fun openingTwiceKeepsData() = runTest {
        val file = File.createTempFile("session", ".db").apply { deleteOnExit() }
        val assets = DirectoryAssetSource(shared.parentFile)
        Database.open(file.path, assets, JvmDriverErrors).use { SessionCards(it).addPending(pending("p1")) }
        Database.open(file.path, assets, JvmDriverErrors).use { assertEquals(listOf("p1"), SessionCards(it).state().pendingQueue.map { c -> c.id }) }
    }

    private fun dump(db: SQLiteConnection): JsonObject = buildJsonObject {
        put("tables", JsonArray(db.query("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name") {
            it.getText(0) to it.getText(1)
        }.map { (name, sql) -> table(db, name, sql) }))
    }

    private fun table(db: SQLiteConnection, name: String, sql: String) = buildJsonObject {
        put("name", name)
        put("autoincrement", "AUTOINCREMENT" in sql.uppercase())
        put("columns", JsonArray(
            db.query("PRAGMA table_info(\"$name\")") {
                buildJsonObject {
                    put("name", it.getText(1))
                    put("type", it.getText(2))
                    put("notnull", it.getLong(3))
                    put("default", if (it.isNull(4)) JsonNull else JsonPrimitive(it.getText(4)))
                    put("pk", it.getLong(5))
                }
            }.sortedBy { (it["name"] as JsonPrimitive).content },
        ))
        put("foreignKeys", JsonArray(
            db.query("PRAGMA foreign_key_list(\"$name\")") {
                buildJsonObject {
                    put("from", it.getText(3))
                    put("table", it.getText(2))
                    put("to", if (it.isNull(4)) JsonNull else JsonPrimitive(it.getText(4)))
                    put("onDelete", it.getText(6))
                }
            }.sortedWith(compareBy({ (it["from"] as JsonPrimitive).content }, { (it["table"] as JsonPrimitive).content })),
        ))
        put("indexes", JsonArray(
            db.query(
                "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL ORDER BY name", name,
            ) {
                buildJsonObject {
                    put("name", it.getText(0))
                    put("sql", it.getText(1).split(Regex("\\s+")).filter(String::isNotEmpty).joinToString(" "))
                }
            },
        ))
    }
}

internal fun pending(id: String, createdAt: Long = 1) = PendingCard(
    id = id, word = "w$id", definition = "d", createdAt = createdAt, deckName = "Deck", modelName = "Model",
)
