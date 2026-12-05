package com.ianhuntisaak.defs.core.enforcement

/**
 * The Kotlin counterparts of the Python enforcement tests (`test_gateway_enforcement.py`,
 * `test_thin_adapters.py`) and the cost-safety rules in root `CLAUDE.md`. Each rule is a pure
 * function over sources, so `SourceRulesTest` can show every rule firing.
 *
 * Paths are `/`-separated and relative to `android/` (e.g. `core/src/main/kotlin/…/cost/Gateway.kt`).
 */
object SourceRules {
    data class Violation(val path: String, val line: Int, val rule: String) {
        override fun toString() = "$path:$line  $rule"
    }

    private const val CORE = "com.ianhuntisaak.defs.core"
    private val PROVIDER_PACKAGE = Regex("""\b${Regex.escape(CORE)}\.(ai|tts)\.providers\b""")
    private val OKHTTP = Regex("""\bokhttp3\b""")
    private val RESOLVER_DELETE = Regex("""\bresolver\s*\.\s*delete\s*\(""")
    private val TRANSPORT_REMOVER = Regex("""\bfun\s+(?:delete|remove)\w*\s*\(""")
    private val SQLITE_EXCEPTION = Regex("""\bSQLiteException\b""")
    private val BROAD_CATCH = Regex(
        """catch\s*\(\s*\w+\s*:\s*(?:kotlin\.|java\.lang\.)?(?:Exception|Throwable|RuntimeException|Error)\s*\)""" +
            """|\brunCatching\b|exception\s*<\s*(?:Exception|Throwable|RuntimeException)\s*>""",
    )
    // The sealed base and its subclasses (`AiCircuitTripped.PlanRefused`, or imported bare).
    private const val CIRCUIT_TYPE = """(?:[\w.]+\.)?(?:AiCircuitTripped(?:\.\w+)?|WindowExceeded|PlanRefused|PlanExhausted)"""
    private val CIRCUIT_CATCH = Regex("""catch\s*\(\s*\w+\s*:\s*$CIRCUIT_TYPE\s*\)|exception\s*<\s*$CIRCUIT_TYPE\s*>""")
    // A search term is glued to its value (`note:Basic`, `deck:"X"`); prose such as "User note: …" is not.
    private val SEARCH_SYNTAX = Regex("""(?<!\w)(?:deck|note|tag|rated|added|nid|cid|mid):(?=\S)|(?<!\w)is:(?:new|due|review|learn|suspended|buried)""")

    // `\s`, `\d`, `\w`, `\b` and their negations as a raw string spells them (`\s`, not the escaped
    // backslash `\\s`); an escaped string spells them `\\s`, where `\\b` is also JSON's backspace escape.
    private val RAW_SHORTHAND = Regex("""(?<!\\)(?:\\\\)*\\[sSdDwWbB]""")
    private val ESCAPED_SHORTHAND = Regex("""(?<!\\)(?:\\\\\\\\)*\\\\[sSdDwW]""")

    private fun isProviderFile(path: String) = "/core/ai/providers/" in path || "/core/tts/providers/" in path
    private fun fileName(path: String) = path.substringAfterLast('/')

    private fun scan(source: KotlinSource, regex: Regex, rule: String): List<Violation> =
        regex.findAll(source.code).map { Violation(source.path, source.lineOf(it.range.first), rule) }.toList()

    /** Only `Gateway.kt` (and the provider packages themselves) reach a paid provider. */
    fun providerImports(source: KotlinSource): List<Violation> =
        if (fileName(source.path) == "Gateway.kt" || isProviderFile(source.path)) emptyList()
        else scan(source, PROVIDER_PACKAGE, "only Gateway.kt may use the ai/tts provider packages")

    /** HTTP clients exist only in the provider packages (an unmetered side channel otherwise). */
    fun okhttp(source: KotlinSource): List<Violation> =
        if (source.path.startsWith("core/") && isProviderFile(source.path)) emptyList()
        else scan(source, OKHTTP, "okhttp3 only in core's ai/tts provider packages")

    /** No catch-all: catch the specific exceptions a call raises (root CLAUDE.md). */
    fun broadCatch(source: KotlinSource): List<Violation> =
        scan(source, BROAD_CATCH, "no catch of Exception/Throwable/RuntimeException/Error and no runCatching")

    /** A breaker trip is reported in exactly two places: `Sse.kt` and the 429 handler in `WebApp.kt`. */
    fun circuitCaught(source: KotlinSource): List<Violation> =
        if (fileName(source.path) in setOf("Sse.kt", "WebApp.kt")) emptyList()
        else scan(source, CIRCUIT_CATCH, "AiCircuitTripped is handled only in Sse.kt and WebApp.kt")

    /** Anki search syntax is built only in `Headwords.kt` (transports and routes pass it through). */
    fun searchSyntax(source: KotlinSource): List<Violation> =
        if (fileName(source.path) == "Headwords.kt") emptyList()
        else source.strings.filter { SEARCH_SYNTAX.containsMatchIn(it.text) }
            .map { Violation(source.path, it.line, "Anki search syntax only in Headwords.kt") }

    /**
     * No regex shorthand class in a string: Android's ICU engine reads `\s`, `\d`, `\w` and `\b`
     * differently from the JVM the tests run on, so a pattern spells its class out (`text/RegexClasses.kt`).
     */
    fun regexShorthand(source: KotlinSource): List<Violation> =
        source.strings.filter { (if (it.raw) RAW_SHORTHAND else ESCAPED_SHORTHAND).containsMatchIn(it.text) }
            .map { Violation(source.path, it.line, "no \\s \\d \\w \\b in a regex: spell the class out (RegexClasses.kt)") }

    /**
     * `androidx.sqlite.SQLiteException` is a class on the JVM but an alias of
     * `android.database.SQLException` on Android, so `:core` naming it compiles and tests green yet
     * fails to load on the phone. `:core` catches `StorageError` (made by the host's `DriverErrors`).
     */
    fun sqliteException(source: KotlinSource): List<Violation> =
        if (!source.path.startsWith("core/")) emptyList()
        else scan(source, SQLITE_EXCEPTION, "no SQLiteException in :core: catch StorageError (DriverErrors)")

    /**
     * The app never deletes a note (root CLAUDE.md): no `resolver.delete(` in `:core` or `:app`, and
     * the transport (`AnkiTransport.kt`) declares no `fun delete…`/`fun remove…`.
     */
    fun noteDeletion(source: KotlinSource): List<Violation> =
        scan(source, RESOLVER_DELETE, "the app never deletes from AnkiDroid: no resolver.delete(") +
            if (fileName(source.path) == "AnkiTransport.kt") scan(source, TRANSPORT_REMOVER, "AnkiTransport declares no delete or remove")
            else emptyList()

    val ALL: List<(KotlinSource) -> List<Violation>> =
        listOf(::providerImports, ::okhttp, ::broadCatch, ::circuitCaught, ::searchSyntax, ::regexShorthand, ::sqliteException, ::noteDeletion)
}
