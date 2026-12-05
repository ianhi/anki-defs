package com.ianhuntisaak.defs.core.anki

import kotlinx.coroutines.runBlocking
import com.ianhuntisaak.defs.core.settings.LanguageConfig
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull

/** The decisions the engine makes over a transport: duplicates, the delete guard, card building. */
class AnkiEngineTest {
    private val settings = TestShared.defaultSettings.copy(
        languages = listOf(LanguageConfig(code = "bn-IN", chatDeck = "Bangla::Chat")),
        activeLanguage = "bn-IN",
        deckLanguages = mapOf("Bangla" to "bn-IN", "Immersion" to "bn-IN", "Spanish" to "es-MX"),
    )
    private val wordModel = FakeModel(mutableListOf("Word", "Definition"))
    private val transport = FakeTransport(
        decks = mutableListOf("Bangla::Chat", "Bangla::Vocab", "Immersion", "Spanish"),
        models = mutableMapOf("basic" to wordModel),
        notes = listOf(
            FakeNote(1, "Bangla::Vocab", "basic", mapOf("Word" to "বই"), listOf(AUTO_GENERATED_TAG), studied = true),
            FakeNote(2, "Immersion", "basic", mapOf("Word" to "কলম"), listOf("mine")),
            FakeNote(3, "Spanish", "basic", mapOf("Word" to "casa")),
        ),
    )
    private val engine = testEngine(transport, settings)

    @Test
    fun `a word studied in another deck of the language is a duplicate, one of another language is not`() = runTest {
        assertEquals(1, engine.searchWord("বই", "Bangla::Chat")?.noteId)
        assertEquals(2, engine.searchWord("কলম", "Bangla::Chat")?.noteId)
        assertNull(engine.searchWord("casa", "Bangla::Chat"))
    }

    @Test
    fun `the duplicate check matches the whole field regardless of case`() = runTest {
        assertEquals(3, engine.searchWord("CASA", "Spanish")?.noteId)
        assertNull(engine.searchWord("ca", "Spanish"))
    }

    @Test
    fun `with Anki unreachable a word seen before is still a duplicate`() = runTest {
        engine.status() // refreshes the chat deck's language
        transport.unavailable = true
        assertEquals(0, engine.searchWord("বই", "Bangla::Chat")?.noteId)
        assertNull(engine.searchWord("unseen", "Bangla::Chat"))
    }

    @Test
    fun `the status poll fills the duplicate set and tolerates an unreachable collection`() = runTest {
        assertEquals(true, engine.status().connected)
        assertEquals(setOf("বই", "কলম"), engine.wordCache.cachedWords("Bangla::Chat", settings.languageSettings))
        transport.unavailable = true
        assertEquals(false, engine.status().connected)
    }

    @Test
    fun `known words are the studied headwords of every deck of the language`() = runBlocking {
        assertEquals(listOf("বই"), engine.knownWords("Bangla::Chat").headwords)
        assertEquals(emptyList(), engine.knownWords("Spanish").headwords)
    }

    private val content = NoteContent("পানি", "water", "জল", "আমি **পানি** খাই", "I drink water")

    @Test
    fun `a card makes its note type once, tags the note and joins the duplicate set`() = runTest {
        val first = engine.createCard("Bangla::Chat", CardType.Vocab, content)
        assertEquals("anki-defs-bn-IN", first.modelName)
        val note = transport.notes.getValue(first.noteId)
        assertEquals(listOf(AUTO_GENERATED_TAG), note.tags)
        assertEquals("পানি", note.fields["Word"])
        assertEquals(first.noteId, engine.searchWord("পানি", "Bangla::Chat")?.noteId)

        engine.createCard("Bangla::Chat", CardType.Vocab, content.copy(word = "ঘর"))
        assertEquals(listOf<ModelWrite>(ModelWrite.Created("anki-defs-bn-IN")), transport.modelWrites)
        assertNotNull(engine.wordCache.cachedWords("Immersion", settings.languageSettings).find { it == "ঘর" })
    }

    @Test
    fun `audio clips are made in the language's speech locale and saved as media`() = runTest {
        val spoken = mutableListOf<Pair<String, String>>()
        val speaking = settings.copy(ttsEnabled = true)
        val clips = AudioClips { _, _, locale, saveMedia ->
            NoteAudio { text ->
                spoken += text to locale
                "[sound:${saveMedia("clip${spoken.size}.mp3", byteArrayOf())}]"
            }
        }
        val card = testEngine(transport, speaking, audio = clips).createCard("Bangla::Chat", CardType.Vocab, content)
        assertEquals(listOf("পানি" to "bn-IN", content.example to "bn-IN"), spoken)
        assertEquals(listOf("clip1.mp3", "clip2.mp3"), transport.media)
        assertEquals("[sound:clip1.mp3]", transport.notes.getValue(card.noteId).fields["WordAudio"])
    }

    @Test
    fun `a cloze whose example marks no word is refused before anything is written`() = runTest {
        assertFailsWith<IllegalArgumentException> {
            engine.createCard("Bangla::Chat", CardType.Cloze, content.copy(example = "আমি পানি খাই"))
        }
        assertEquals(emptySet(), transport.notes.keys - setOf(1L, 2L, 3L))
    }

    /** An engine over a deck holding বই, যাওয়া and সতর্ক, with [cachedLemmas] as the lemma cache and the word set filled. */
    private suspend fun inflectionEngine(cachedLemmas: Map<String, String> = emptyMap()): Pair<FakeTransport, AnkiEngine> {
        val notes = listOf("বই", "যাওয়া", "সতর্ক").mapIndexed { index, word ->
            FakeNote(index + 1L, "Bangla::Vocab", "basic", mapOf("Word" to word))
        }
        val fake = FakeTransport(
            decks = mutableListOf("Bangla::Chat", "Bangla::Vocab"),
            models = mutableMapOf("basic" to wordModel),
            notes = notes,
        )
        return fake to testEngine(fake, settings, MapLemmas(cachedLemmas)).also { it.status() }
    }

    @Test
    fun `an inflected form of a headword is a duplicate of its note`() = runTest {
        val (_, inflected) = inflectionEngine()
        assertEquals(1, inflected.searchWord("বইগুলো", "Bangla::Chat")?.noteId)
    }

    @Test
    fun `with Anki unreachable an inflected form is still a duplicate`() = runTest {
        val (fake, inflected) = inflectionEngine()
        fake.unavailable = true
        assertEquals(0, inflected.searchWord("বইগুলো", "Bangla::Chat")?.noteId)
        assertNull(inflected.searchWord("কলম", "Bangla::Chat"))
    }

    @Test
    fun `a cached lemma finds the headword note, also offline`() = runTest {
        val (fake, inflected) = inflectionEngine(mapOf("গেলাম" to "যাওয়া"))
        assertEquals(2, inflected.searchWord("গেলাম", "Bangla::Chat")?.noteId)
        fake.unavailable = true
        assertEquals(0, inflected.searchWord("গেলাম", "Bangla::Chat")?.noteId)
    }

    @Test
    fun `a derived word is not a duplicate of its stem`() = runTest {
        val (_, inflected) = inflectionEngine()
        assertEquals(3, inflected.searchWord("সতর্ক", "Bangla::Chat")?.noteId)
        assertNull(inflected.searchWord("সতর্কতা", "Bangla::Chat"))
    }

    @Test
    fun `a word that only ends like a suffix is not a duplicate`() = runTest {
        val (_, inflected) = inflectionEngine()
        assertNull(inflected.searchWord("টেবিলে", "Bangla::Chat"))
    }
}
