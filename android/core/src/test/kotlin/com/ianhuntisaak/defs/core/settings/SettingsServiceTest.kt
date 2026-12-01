package com.ianhuntisaak.defs.core.settings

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

private class InMemorySecretStore : SecretStore {
    val values = mutableMapOf<SecretField, String>()
    override fun read(field: SecretField): String? = values[field]
    override fun write(field: SecretField, value: String?) {
        if (value == null) values.remove(field) else values[field] = value
    }
}

class SettingsServiceTest {
    private val file: Path = Files.createTempDirectory("settings").resolve("settings.json")
    private val secrets = InMemorySecretStore()

    private fun service(store: SettingsStore = JsonFileSettingsStore(file)) = SettingsService(
        store, secrets, SettingsFixtures.defaults, SettingsFixtures.story, SettingsFixtures.ttsVoices,
    )

    @Test
    fun aSecretIsNeverWrittenToTheSettingsFile() {
        service().save(SettingsPatch(openRouterApiKey = "sk-or-secret", kurdishttsApiKey = "kt-secret", openRouterModel = "m"))

        val text = file.readText()
        assertFalse("sk-or-secret" in text || "kt-secret" in text, text)
        assertEquals("sk-or-secret", secrets.values[SecretField.OpenRouterApiKey])
        assertEquals("sk-or-secret", service().settings().openRouterApiKey)
        assertEquals("m", service().settings().openRouterModel)
    }

    @Test
    fun aMaskedKeyFromTheClientNeverReplacesTheRealOne() {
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
    fun anEmptySecretDeletesIt() {
        val svc = service()
        svc.save(SettingsPatch(ttsGoogleApiKey = "g"))
        svc.save(SettingsPatch(ttsGoogleApiKey = ""))

        assertNull(secrets.values[SecretField.TtsGoogleApiKey])
    }

    @Test
    fun mergeOrderIsDefaultsThenStoredThenSecrets() {
        val defaults = SettingsFixtures.defaults
        val stored = SettingsPatch(openRouterModel = "stored-model", translationPrefix = "xx:", openRouterApiKey = "in-file")
        val merged = mergeSettings(defaults, stored, mapOf(SecretField.OpenRouterApiKey to "from-secrets"))

        assertEquals("stored-model", merged.openRouterModel)
        assertEquals(defaults.noteTypePrefix, merged.noteTypePrefix)
        assertEquals("from-secrets", merged.openRouterApiKey)
        assertEquals("", mergeSettings(defaults, stored, emptyMap()).openRouterApiKey)
    }

    @Test
    fun aSaveStoresOnlyWhatWasSetAndCanonicalizesLanguages() {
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
    fun concurrentSavesDoNotDropEachOthersFields() {
        val slowStore = object : SettingsStore {
            private val inner = JsonFileSettingsStore(file)
            override fun read(): SettingsPatch = inner.read().also { Thread.sleep(2) }
            override fun write(stored: SettingsPatch) = inner.write(stored)
        }
        val svc = service(slowStore)
        val start = CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        val saves = listOf(SettingsPatch(openRouterModel = "m"), SettingsPatch(translationPrefix = "p:")).map { patch ->
            pool.submit { start.await(); svc.save(patch) }
        }
        start.countDown()
        saves.forEach { it.get() }
        pool.shutdown()

        assertEquals("m", svc.settings().openRouterModel)
        assertEquals("p:", svc.settings().translationPrefix)
    }

    @Test
    fun theSettingsFileIsReplacedWholeAndALeftoverTempFileIsNotKept() {
        val store = JsonFileSettingsStore(file)
        store.write(SettingsPatch(openRouterModel = "a"))
        store.write(SettingsPatch(openRouterModel = "b"))

        assertEquals("b", store.read().openRouterModel)
        assertTrue(Files.list(file.parent).use { it.count() } == 1L)
    }

    @Test
    fun aCorruptFileReadsAsEmpty() {
        Files.writeString(file, "{ not json")
        assertEquals(SettingsPatch(), JsonFileSettingsStore(file).read())
    }

    @Test
    fun theUpdateShapeHasEverySettingExceptServerOwnedOnes() {
        fun names(d: kotlinx.serialization.descriptors.SerialDescriptor) = (0 until d.elementsCount).map(d::getElementName).toSet()
        val settings = names(Settings.serializer().descriptor)
        val patch = names(SettingsPatch.serializer().descriptor)

        assertEquals(setOf("apiToken"), settings - patch)
        assertEquals(emptySet(), patch - settings)
    }
}
