package com.ianhuntisaak.defs.core.enforcement

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Each rule fires on a violation and stays quiet on the allowed form. */
class SourceRulesTest {
    private val routes = "core/src/main/kotlin/com/ianhuntisaak/defs/core/server/routes/Common.kt"
    private fun src(path: String, text: String) = KotlinSource(path, text)
    private fun lines(v: List<SourceRules.Violation>) = v.map { it.line }

    @Test
    fun providerPackagesOnlyFromTheGateway() {
        val import = "package x\nimport com.ianhuntisaak.defs.core.ai.providers.OpenRouter\n"
        assertEquals(listOf(2), lines(SourceRules.providerImports(src(routes, import))))
        assertEquals(1, SourceRules.providerImports(src(routes, "val p = com.ianhuntisaak.defs.core.tts.providers.GoogleTts()")).size)
        assertTrue(SourceRules.providerImports(src("core/src/main/kotlin/com/ianhuntisaak/defs/core/cost/Gateway.kt", import)).isEmpty())
        assertTrue(SourceRules.providerImports(src(routes, "// see com.ianhuntisaak.defs.core.ai.providers\n")).isEmpty())
    }

    @Test
    fun okhttpOnlyInProviders() {
        val import = "import okhttp3.OkHttpClient\n"
        assertEquals(1, SourceRules.okhttp(src(routes, import)).size)
        assertEquals(1, SourceRules.okhttp(src("app/src/main/kotlin/com/ianhuntisaak/defs/DefsApp.kt", import)).size)
        assertTrue(SourceRules.okhttp(src("core/src/main/kotlin/com/ianhuntisaak/defs/core/ai/providers/OpenRouter.kt", import)).isEmpty())
    }

    @Test
    fun broadCatchesAreRefused() {
        listOf(
            "try { f() } catch (e: Exception) { }",
            "try { f() } catch (_: Throwable) { }",
            "try { f() } catch (e: kotlin.RuntimeException) { }",
            "val r = runCatching { f() }",
            "install(StatusPages) { exception<Throwable> { c, e -> } }",
        ).forEach { assertEquals(1, SourceRules.broadCatch(src(routes, it)).size, it) }
        assertTrue(SourceRules.broadCatch(src(routes, "try { f() } catch (e: IOException) { }")).isEmpty())
        assertTrue(SourceRules.broadCatch(src(routes, "/** never catch (e: Exception) */\nval s = \"catch (e: Exception)\"")).isEmpty())
    }

    @Test
    fun circuitTripCaughtOnlyInTheTwoReporters() {
        val catching = "try { g() } catch (e: AiCircuitTripped) { }"
        assertEquals(1, SourceRules.circuitCaught(src(routes, catching)).size)
        assertEquals(1, SourceRules.circuitCaught(src(routes, "exception<AiCircuitTripped> { c, e -> }")).size)
        assertEquals(1, SourceRules.circuitCaught(src(routes, "try { g() } catch (e: AiCircuitTripped.PlanRefused) { }")).size)
        assertEquals(1, SourceRules.circuitCaught(src(routes, "try { g() } catch (e: WindowExceeded) { }")).size)
        assertTrue(SourceRules.circuitCaught(src("core/src/main/kotlin/com/ianhuntisaak/defs/core/server/Sse.kt", catching)).isEmpty())
        assertTrue(SourceRules.circuitCaught(src("core/src/main/kotlin/com/ianhuntisaak/defs/core/server/WebApp.kt", catching)).isEmpty())
    }

    @Test
    fun theAppNeverDeletesANote() {
        val transport = "app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidTransport.kt"
        assertEquals(1, SourceRules.noteDeletion(src(transport, "for (id in ids) resolver.delete(uri, null, null)")).size)
        assertEquals(1, SourceRules.noteDeletion(src(routes, "context.contentResolver.let { resolver .delete (u) }")).size)
        val iface = "core/src/main/kotlin/com/ianhuntisaak/defs/core/anki/AnkiTransport.kt"
        assertEquals(1, SourceRules.noteDeletion(src(iface, "interface AnkiTransport {\n    fun deleteNotes(ids: List<Long>)\n}")).size)
        assertEquals(1, SourceRules.noteDeletion(src(iface, "    fun removeNote(id: Long)")).size)
        assertTrue(SourceRules.noteDeletion(src(iface, "    fun addNote(deck: String): Long")).isEmpty())
        assertTrue(SourceRules.noteDeletion(src(transport, "// resolver.delete( is never called\nresolver.query(uri)")).isEmpty())
    }

    @Test
    fun searchSyntaxOnlyInHeadwords() {
        val transport = "app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidTransport.kt"
        listOf("\"deck:\\\"\$name\\\"\"", "\"-is:new\"", "\"tag:auto-generated\"", "\"\"\"note:\"x\"\"\"\"").forEach {
            assertEquals(1, SourceRules.searchSyntax(src(transport, "val q = $it")).size, it)
        }
        assertTrue(SourceRules.searchSyntax(src(transport, "fun add(note: String, deck: String) = Unit")).isEmpty())
        assertTrue(SourceRules.searchSyntax(src(transport, "val m = \"Deck: missing\"")).isEmpty())
        assertTrue(SourceRules.searchSyntax(src(transport, "val m = \"(User note: \$note)\"")).isEmpty())
        assertTrue(SourceRules.searchSyntax(src("core/src/main/kotlin/com/ianhuntisaak/defs/core/anki/Headwords.kt", "val q = \"deck:x\"")).isEmpty())
    }

    @Test
    fun regexShorthandIsRefused() {
        listOf(
            "val r = Regex(\"\"\"a\\s+b\"\"\")",
            "val r = Regex(\"\"\"\\d+\"\"\")",
            "val r = Regex(\"\\\\w+\")",
            "val r = Regex(\"\"\"x\\b\"\"\")",
        ).forEach { assertEquals(1, SourceRules.regexShorthand(src(routes, it)).size, it) }
        assertTrue(SourceRules.regexShorthand(src(routes, "val r = Regex(\"\"\"[\\t ]\\p{Nd}+\"\"\")")).isEmpty())
        assertTrue(SourceRules.regexShorthand(src(routes, "val r = Regex(\"\"\"[\\\\]s\"\"\") + \"\\\\b\"")).isEmpty())
        assertTrue(SourceRules.regexShorthand(src(routes, "// matches \\s\nval x = 1")).isEmpty())
    }

    @Test
    fun lexerKeepsLineNumbersAcrossCommentsAndStrings() {
        val s = src(routes, "/* a\nb */\nval x = \"\"\"\nraw\n\"\"\"\ncatch (e: Exception) {}\n")
        assertEquals(listOf(6), lines(SourceRules.broadCatch(s)))
        assertEquals(listOf(3), s.strings.map { it.line })
    }

    @Test
    fun coreNeverNamesTheJvmOnlySqliteException() {
        val code = "import androidx.sqlite.SQLiteException\n"
        assertEquals(listOf(1), lines(SourceRules.sqliteException(src(routes, code))))
        assertTrue(SourceRules.sqliteException(src("app/src/main/kotlin/com/ianhuntisaak/defs/DefsApp.kt", code)).isEmpty())
        assertTrue(SourceRules.sqliteException(src(routes, "/** not SQLiteException */\nval x = 1")).isEmpty())
    }
}
