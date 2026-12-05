package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.db.JvmDriverErrors
import com.ianhuntisaak.defs.core.cost.FakeClock
import com.ianhuntisaak.defs.core.db.Database
import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds

/**
 * `test_word_cache.py`: the duplicate set (refresh with its TTL, persistence, adding a word), the
 * studied set, and when a refresh may start the paid index build.
 */
class WordCacheTest {
    private val clock = FakeClock()
    private val settings = LanguageSettings(
        languages = listOf(LanguageConfig(code = "bn-IN")),
        deckLanguages = mapOf("Bangla" to "bn-IN", "Immersion" to "bn-IN", "Spanish" to "es-MX"),
        activeLanguage = "bn-IN",
    )

    private val notesByDeck = mutableMapOf<String, List<NoteInfo>>()
    private val fetched = mutableListOf<String>()
    private var failing = false

    private fun note(word: String, vararg extra: Pair<String, String>) = NoteInfo(
        noteId = 1,
        modelName = "m",
        tags = emptyList(),
        fields = (listOf("Word" to word) + extra).withIndex().associate { (i, f) -> f.first to NoteField(f.second, i) },
    )

    private val lemmaCache = mutableMapOf<String, String>()
    private var studiedNotes = KnownWords(emptyList(), emptyList())
    private val indexed = mutableListOf<Pair<String, Set<String>>>()
    private val indexer = DeckIndexer { root, headwords, _ -> indexed += root to headwords }

    private suspend fun cache(store: WordCacheStore? = null) = WordCache(
        store ?: WordCacheStore(Database.open(":memory:", TestShared.assets, JvmDriverErrors)),
        LanguageResolver(TestShared.files.languages),
        TestShared.files.limits.wordCache,
        MapLemmas(lemmaCache),
        clock,
        fetchKnown = { studiedNotes },
    ) { root ->
        if (failing) throw AnkiUnavailable("down")
        fetched += root
        notesByDeck[root].orEmpty()
    }

    @Test
    fun `a language's duplicate set is the union over its top-level decks`() = runTest {
        notesByDeck["Bangla"] = listOf(note("বই"))
        notesByDeck["Immersion"] = listOf(note("Casa"))
        val cache = cache()
        cache.refresh("Bangla::Chat", settings)
        assertEquals(setOf("বই", "casa"), cache.cachedWords("Bangla::Chat", settings))
        assertEquals(emptySet(), cache.cachedWords("Spanish", settings))
    }

    @Test
    fun `words studied only inside sentences are in the set, as the paid index never sees them`() = runTest {
        val sentence = "আমি বই পড়ি"
        notesByDeck["Bangla"] = listOf(note("x", "Sentence" to sentence), note("y", "Sentence" to sentence))
        val cache = cache()
        cache.refresh("Bangla", settings)
        assertEquals(setOf("x", "y", "আমি", "বই", "পড়ি"), cache.cachedWords("Bangla", settings))
    }

    @Test
    fun `a deck refreshed within five minutes is not read again unless forced`() = runTest {
        notesByDeck["Bangla"] = listOf(note("বই"))
        val cache = cache()
        cache.refresh("Bangla", settings)
        clock.current += 4.minutes
        cache.refresh("Bangla", settings)
        assertEquals(1, fetched.count { it == "Bangla" })
        cache.refresh("Bangla", settings, force = true)
        assertEquals(2, fetched.count { it == "Bangla" })
        clock.current += 5.minutes
        cache.refresh("Bangla", settings)
        assertEquals(3, fetched.count { it == "Bangla" })
    }

    @Test
    fun `a failed refresh is not stamped, so the next call reads again`() = runTest {
        notesByDeck["Bangla"] = listOf(note("বই"))
        val cache = cache()
        failing = true
        assertFailsWith<AnkiUnavailable> { cache.refresh("Bangla", settings) }
        failing = false
        clock.current += 1.seconds
        cache.refresh("Bangla", settings)
        assertEquals(setOf("বই"), cache.cachedWords("Bangla", settings))
    }

    @Test
    fun `a refresh replaces what the deck had, and the set survives a restart`() = runTest {
        val store = WordCacheStore(Database.open(":memory:", TestShared.assets, JvmDriverErrors))
        notesByDeck["Bangla"] = listOf(note("পুরনো"))
        val first = cache(store)
        first.refresh("Bangla", settings)
        notesByDeck["Bangla"] = listOf(note("নতুন"))
        first.refresh("Bangla", settings, force = true)
        assertEquals(setOf("নতুন"), cache(store).cachedWords("Bangla", settings))
    }

    @Test
    fun `an added word is a duplicate at once and is kept`() = runTest {
        val store = WordCacheStore(Database.open(":memory:", TestShared.assets, JvmDriverErrors))
        val cache = cache(store)
        cache.addWord("Casa", "Immersion::Chat")
        assertEquals(setOf("casa"), cache.cachedWords("Bangla", settings))
        assertEquals(mapOf("Immersion" to setOf("casa")), store.load())
    }

    @Test
    fun `only a refresh given an indexer indexes, and a fresh deck is not read or indexed again`() = runTest {
        notesByDeck["Bangla"] = listOf(note("বাজারে", "Sentence" to "আমি বাজারে যাই"), note("x", "Sentence" to "আমি বাজারে যাই"))
        val cache = cache()
        cache.refresh("Bangla", settings, force = true)
        assertEquals(emptyList(), indexed)

        // Fresh, but never indexed: the first refresh with an indexer reads and indexes (headwords only).
        cache.refresh("Bangla", settings, indexer = indexer)
        // Immersion is the language's other top-level deck: it is indexed too, with no headwords.
        val once = listOf("Bangla" to setOf("বাজারে", "x"), "Immersion" to emptySet())
        assertEquals(once, indexed)

        clock.current += 4.minutes
        cache.refresh("Bangla", settings, indexer = indexer)
        assertEquals(once, indexed, "within the TTL an indexed deck is left alone")
    }

    @Test
    fun `cached dictionary forms of headwords join both sets`() = runTest {
        lemmaCache["বাজারে"] = "বাজার"
        notesByDeck["Bangla"] = listOf(note("বাজারে"))
        studiedNotes = KnownWords(headwords = listOf("বাজারে"), forms = listOf("যাই"))
        val cache = cache()
        cache.refresh("Bangla", settings)
        assertEquals(setOf("বাজারে", "বাজার"), cache.cachedWords("Bangla", settings))
        assertEquals(setOf("বাজারে", "বাজার", "যাই"), cache.studiedWords("Bangla", settings))
    }

    @Test
    fun `the studied set is read once per language within the TTL unless forced`() = runTest {
        studiedNotes = KnownWords(listOf("বই"), emptyList())
        val cache = cache()
        assertEquals(setOf("বই"), cache.studiedWords("Bangla", settings))
        studiedNotes = KnownWords(listOf("বই", "জল"), emptyList())
        assertEquals(setOf("বই"), cache.studiedWords("Immersion", settings))
        assertEquals(setOf("বই", "জল"), cache.studiedWords("Bangla", settings, force = true))
    }
}
