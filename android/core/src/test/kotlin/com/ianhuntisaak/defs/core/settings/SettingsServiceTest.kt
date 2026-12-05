package com.ianhuntisaak.defs.core.settings

import kotlinx.coroutines.runBlocking
import com.ianhuntisaak.defs.core.conformance.SettingsFixtures
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import kotlin.io.path.readText
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class SettingsServiceTest {
    private val file: Path = Files.createTempDirectory("settings").resolve("settings.json")
    private val secrets = InMemorySecretStore()

    private fun service(store: SettingsStore = JsonFileSettingsStore(file)) = SettingsService(
        store, secrets, SettingsFixtures.defaults, SettingsFixtures.story, SettingsFixtures.ttsVoices,
    )

    @Test
    fun aSecretIsNeverWrittenToTheSettingsFile() = runBlocking<Unit> {
        service().save(SettingsPatch(openRouterApiKey = "sk-or-secret", kurdishttsApiKey = "kt-secret", openRouterModel = "m"))

        val text = file.readText()
        assertFalse("sk-or-secret" in text || "kt-secret" in text, text)
        assertEquals("sk-or-secret", secrets.values[SecretField.OpenRouterApiKey])
        assertEquals("sk-or-secret", service().settings().openRouterApiKey)
        assertEquals("m", service().settings().openRouterModel)
    }

    @Test
    fun anUnknownCardTypeInTheFileDropsOnlyThatEntry() = runBlocking<Unit> {
        java.nio.file.Files.writeString(file, """{"openRouterModel":"m","defaultCardTypes":["vocab","bogus"],"translationPrefix":"p:"}""")

        val read = service().settings()

        assertEquals(listOf(com.ianhuntisaak.defs.core.anki.CardType.Vocab), read.defaultCardTypes)
        assertEquals("m", read.openRouterModel)
        assertEquals("p:", read.translationPrefix)
    }

    @Test
    fun aMaskedKeyFromTheClientNeverReplacesTheRealOne() = runBlocking<Unit> {
        val svc = service()
        svc.save(SettingsPatch(openRouterApiKey = "sk-or-real-1234"))
        val shown = SettingsFixtures.fields.masked(svc.settings())

        val body = buildJsonObject {
            put("openRouterApiKey", shown.openRouterApiKey)
            put("openRouterModel", "other")
        }
        svc.save(SettingsFixtures.fields.parseUpdate(body))

        assertEquals("sk-or-real-1234", svc.settings().openRouterApiKey)
        assertEquals("other", svc.settings().openRouterModel)
        assertNull(shown.apiToken)
    }

    @Test
    fun anEmptySecretDeletesIt() = runBlocking<Unit> {
        val svc = service()
        svc.save(SettingsPatch(ttsGoogleApiKey = "g"))
        svc.save(SettingsPatch(ttsGoogleApiKey = ""))

        assertNull(secrets.values[SecretField.TtsGoogleApiKey])
    }

    @Test
    fun mergeOrderIsDefaultsThenStoredThenSecrets() = runBlocking<Unit> {
        val defaults = SettingsFixtures.defaults
        val stored = SettingsPatch(openRouterModel = "stored-model", translationPrefix = "xx:", openRouterApiKey = "in-file")
        val merged = mergeSettings(defaults, stored, mapOf(SecretField.OpenRouterApiKey to "from-secrets"))

        assertEquals("stored-model", merged.openRouterModel)
        assertEquals(defaults.noteTypePrefix, merged.noteTypePrefix)
        assertEquals("from-secrets", merged.openRouterApiKey)
        assertEquals("", mergeSettings(defaults, stored, emptyMap()).openRouterApiKey)
    }

    @Test
    fun aSaveStoresOnlyWhatWasSetAndCanonicalizesLanguages() = runBlocking<Unit> {
        val svc = service()
        svc.save(
            SettingsPatch(
                storyTargetKnownPct = kotlinx.serialization.json.JsonPrimitive(150),
                languages = listOf(LanguageConfig(code = " es-MX ", chatDeck = "Spanish::Chat")),
            ),
        )

        val saved = svc.settings()
        assertEquals(98, saved.storyTargetKnownPct)
        assertEquals("es-MX", saved.languages.single().code)
        assertEquals(mapOf("Spanish::Chat" to "es-MX"), saved.deckLanguages)
        assertFalse("openRouterModel" in file.readText())
    }

    @Test
    fun concurrentSavesDoNotDropEachOthersFields() = runBlocking<Unit> {
        val slowStore = object : SettingsStore {
            private val inner = JsonFileSettingsStore(file)
            override fun read(): SettingsPatch = inner.read().also { Thread.sleep(2) }
            override fun write(stored: SettingsPatch) = inner.write(stored)
        }
        val svc = service(slowStore)
        val start = CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        val saves = listOf(SettingsPatch(openRouterModel = "m"), SettingsPatch(translationPrefix = "p:")).map { patch ->
            pool.submit { start.await(); runBlocking { svc.save(patch) } }
        }
        start.countDown()
        saves.forEach { it.get() }
        pool.shutdown()

        assertEquals("m", svc.settings().openRouterModel)
        assertEquals("p:", svc.settings().translationPrefix)
    }

    @Test
    fun theSettingsFileIsReplacedWholeAndALeftoverTempFileIsNotKept() = runBlocking<Unit> {
        val store = JsonFileSettingsStore(file)
        store.write(SettingsPatch(openRouterModel = "a"))
        store.write(SettingsPatch(openRouterModel = "b"))

        assertEquals("b", store.read().openRouterModel)
        assertTrue(Files.list(file.parent).use { it.count() } == 1L)
    }

    @Test
    fun aCorruptFileReadsAsEmpty() = runBlocking<Unit> {
        Files.writeString(file, "{ not json")
        assertEquals(SettingsPatch(), JsonFileSettingsStore(file).read())
    }

    @Test
    fun aSaveKeepsAnUnreadableFileAsideInsteadOfReplacingIt() = runBlocking<Unit> {
        val unreadable = """{"openRouterModel": 42}"""
        Files.writeString(file, unreadable)
        Files.writeString(file.resolveSibling("settings.json.unreadable-1"), "older")
        service().save(SettingsPatch(ttsEnabled = true))
        assertEquals(unreadable, Files.readString(file.resolveSibling("settings.json.unreadable-2")))
        assertEquals("older", Files.readString(file.resolveSibling("settings.json.unreadable-1")))
        assertEquals(true, JsonFileSettingsStore(file).read().ttsEnabled)
    }

    @Test
    fun theUpdateShapeHasEverySettingExceptServerOwnedOnes() = runBlocking<Unit> {
        fun names(d: kotlinx.serialization.descriptors.SerialDescriptor) = (0 until d.elementsCount).map(d::getElementName).toSet()
        val settings = names(Settings.serializer().descriptor)
        val patch = names(SettingsPatch.serializer().descriptor)

        assertEquals(setOf("apiToken"), settings - patch)
        assertEquals(emptySet(), patch - settings)
    }
}
