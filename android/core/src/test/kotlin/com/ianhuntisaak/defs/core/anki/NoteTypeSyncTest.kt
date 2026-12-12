package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** What `test_note_type_sync.py` checks, over the fake collection as the [NoteTypeStore]. */
class NoteTypeSyncTest {
    private val catalog = NoteTypeCatalog.parse(TestShared.files.data(com.ianhuntisaak.defs.core.shared.DataFile.NoteTypes))
    private val language = TestShared.files.languages.getValue("bn-IN")
    private val settings = LanguageSettings(emptyList(), emptyMap(), "")
    private val store = FakeTransport()
    private val sync = NoteTypeSync(store, catalog, LanguageResolver(TestShared.files.languages))
    private val vocab = catalog.render(CardType.Vocab, language, PREFIX, "bn-IN")

    /** The current vocab note type in the collection, optionally missing a field or at an older template version. */
    private fun addCurrentVocab(dropField: String? = null, version: Int? = null) {
        store.models[vocab.modelName] = FakeModel(
            fields = vocab.fields.filter { it != dropField }.toMutableList(),
            templates = vocab.templates.mapValues { (_, t) ->
                if (version == null) t else CardTemplate(t.front.atVersion(version), t.back.atVersion(version))
            },
            css = vocab.css,
        )
    }

    private fun String.atVersion(version: Int) = replace("card-template:v${vocab.version}", "card-template:v$version")

    private fun ensureVocab() = sync.ensure(language, PREFIX, "bn-IN", listOf(CardType.Vocab))

    @Test
    fun `a missing note type is created once, then answered from memory`() {
        assertEquals(mapOf(CardType.Vocab to vocab.modelName), ensureVocab())
        assertEquals(listOf<ModelWrite>(ModelWrite.Created(vocab.modelName)), store.modelWrites)
        store.modelWrites.clear()
        store.unavailable = true // a second ask must not reach the collection
        ensureVocab()
        assertEquals(emptyList(), store.modelWrites)
    }

    @Test
    fun `an up-to-date note type is left alone`() {
        addCurrentVocab()
        ensureVocab()
        assertEquals(emptyList(), store.modelWrites)
    }

    @Test
    fun `an existing note type only gains missing fields, never new templates or CSS`() {
        addCurrentVocab(dropField = "Word", version = 0)
        val before = store.models.getValue(vocab.modelName).let { it.templates to it.css }
        ensureVocab()
        assertEquals(listOf<ModelWrite>(ModelWrite.FieldsAdded(vocab.modelName, listOf("Word"))), store.modelWrites)
        assertEquals(before, store.models.getValue(vocab.modelName).let { it.templates to it.css })
    }

    @Test
    fun `no card types means all of them`() {
        assertEquals(CardType.entries.toSet(), sync.ensure(language, PREFIX, "bn-IN").keys)
    }

    @Test
    fun `pending migrations list missing fields and change nothing`() {
        addCurrentVocab(dropField = "Word")
        assertEquals(
            listOf(PendingMigration(vocab.modelName, listOf("Word"))),
            sync.pendingMigrations(language, PREFIX, "bn-IN", listOf(CardType.Vocab)),
        )
        assertEquals(emptyList(), store.modelWrites)
    }

    @Test
    fun `a new note type and an ensured one are not pending`() {
        assertEquals(emptyList(), sync.pendingMigrations(language, PREFIX, "bn-IN", listOf(CardType.Vocab)))
        ensureVocab()
        store.models.getValue(vocab.modelName).fields.remove("Word")
        assertEquals(emptyList(), sync.pendingMigrations(language, PREFIX, "bn-IN", listOf(CardType.Vocab)))
    }

    @Test
    fun `an up-to-date collection has no template issues`() {
        addCurrentVocab()
        assertEquals(emptyList(), sync.templateIssues(settings, PREFIX))
    }

    @Test
    fun `an older template version is reported, not applied`() {
        addCurrentVocab(version = vocab.version - 1)
        val issue = sync.templateIssues(settings, PREFIX).single()
        assertEquals(vocab.modelName, issue.modelName)
        assertEquals(CardType.Vocab, issue.cardType)
        assertTrue(issue.staleTemplates.isNotEmpty())
        assertTrue(issue.staleTemplates.all { it.currentVersion == vocab.version - 1 })
        assertEquals(emptyList(), issue.missingFields)
        assertEquals(false, issue.cssOutdated)
        assertEquals(emptyList(), store.modelWrites)
    }

    @Test
    fun `a missing field and changed CSS are both reported`() {
        addCurrentVocab(dropField = "Word")
        store.models.getValue(vocab.modelName).css = ".custom {}"
        val issue = sync.templateIssues(settings, PREFIX).single()
        assertEquals(listOf("Word"), issue.missingFields)
        assertTrue(issue.cssOutdated)
        assertEquals(".custom {}", issue.currentCss)
        assertEquals(vocab.css, issue.proposedCss)
    }

    @Test
    fun `other prefixes and unknown languages are ignored`() {
        store.models["other-bn-IN"] = FakeModel(mutableListOf())
        store.models["$PREFIX-xx-NOPE"] = FakeModel(mutableListOf())
        assertEquals(emptyList(), sync.templateIssues(settings, PREFIX))
    }

    @Test
    fun `a multiple-choice cloze note type is read as one, not as a cloze of another language`() {
        val mcCloze = catalog.render(CardType.McCloze, language, PREFIX, "bn-IN")
        store.models[mcCloze.modelName] = FakeModel(mutableListOf(), mcCloze.templates, mcCloze.css)
        val issue = sync.templateIssues(settings, PREFIX).single()
        assertEquals(CardType.McCloze, issue.cardType)
        assertEquals(mcCloze.fields, issue.missingFields)
    }

    @Test
    fun `an update applies overrides and adds missing fields`() {
        addCurrentVocab(dropField = "Word", version = 0)
        val name = vocab.templates.keys.first()
        val result = sync.updateTemplates(vocab.modelName, PREFIX, settings, mapOf(name to TemplateOverride(front = "FRONT")), cssOverride = "CSS")
        assertEquals(TemplateUpdate.Updated(vocab.modelName, vocab.version), result)
        assertEquals(
            listOf(ModelWrite.FieldsAdded(vocab.modelName, listOf("Word")), ModelWrite.TemplatesWritten(vocab.modelName)),
            store.modelWrites,
        )
        val written = store.models.getValue(vocab.modelName)
        assertEquals("FRONT", written.templates.getValue(name).front)
        assertEquals(vocab.templates.getValue(name).back, written.templates.getValue(name).back)
        assertEquals("CSS", written.css)
    }

    @Test
    fun `an unknown note type or language is refused`() {
        assertEquals("Model not found: ${vocab.modelName}", assertIs<TemplateUpdate.Refused>(sync.updateTemplates(vocab.modelName, PREFIX, settings)).message)
        assertTrue(assertIs<TemplateUpdate.Refused>(sync.updateTemplates("$PREFIX-xx-NOPE", PREFIX, settings)).message.startsWith("Unknown language"))
        assertNull(store.modelWrites.firstOrNull())
    }

    @Test
    fun aNoteTypeNotOfTheAppIsNeverWritten() {
        // Parses as the app's vocab type of the same language, but the user named it.
        val lookalike = vocab.modelName.removePrefix("$PREFIX-")
        store.models[lookalike] = FakeModel(mutableListOf())
        val result = sync.updateTemplates(lookalike, PREFIX, settings)
        assertEquals("Not a note type of this app: $lookalike", assertIs<TemplateUpdate.Refused>(result).message)
        assertNull(store.modelWrites.firstOrNull())
    }

    private companion object {
        const val PREFIX = "anki-defs"
    }
}
