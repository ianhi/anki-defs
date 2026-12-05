package com.ianhuntisaak.defs.core.settings

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * The settings: defaults, then the stored file, then the secrets, saved through [store] and
 * [secrets]. Matches `settings_core.SettingsService` (no environment layer, no plain-text secret
 * fallback: the Keystore is always there).
 *
 * Thread-safe. Requests run on their own threads, so every store read and write, and each save
 * as a whole, runs under one lock: two saves at once cannot drop each other's fields. Both
 * operations suspend and run on [Dispatchers.IO] (the file and the Keystore are blocking). The
 * decrypted secrets are cached until the next save, so a read decrypts nothing twice.
 */
class SettingsService(
    private val store: SettingsStore,
    private val secrets: SecretStore,
    private val defaults: Settings,
    private val story: StoryLimits,
    private val ttsVoices: TtsVoiceCatalog,
) {
    private val lock = ReentrantLock()

    /** The stored secrets, decrypted; null until read and again after a save writes any. Guarded by [lock]. */
    private var cachedSecrets: Map<SecretField, String>? = null

    /** The merged settings, including secrets (see [SettingsFields.masked] for a client's view). */
    suspend fun settings(): Settings = withContext(Dispatchers.IO) { lock.withLock { merged(store.read()) } }

    /**
     * Applies a partial [update]: values are validated, secrets go to the [SecretStore] (an empty
     * one deletes it) and everything else to the settings file, with the language list normalized.
     * Returns the settings as saved.
     */
    suspend fun save(update: SettingsPatch): Settings = withContext(Dispatchers.IO) {
        lock.withLock {
            val patch = update.normalized(story)
            cachedSecrets = null
            SecretField.entries.forEach { field -> patch.secret(field)?.let { secrets.write(field, it.ifEmpty { null }) } }
            val stored = store.read().withoutSecrets().overlaid(patch.withoutSecrets())
            store.write(stored.withCanonicalLanguages())
            merged(store.read())
        }
    }

    private fun merged(stored: SettingsPatch): Settings = mergeSettings(defaults, stored, storedSecrets())

    private fun storedSecrets(): Map<SecretField, String> =
        cachedSecrets ?: SecretField.entries.mapNotNull { field ->
            secrets.read(field)?.takeIf { it.isNotEmpty() }?.let { field to it }
        }.toMap().also { cachedSecrets = it }

    /** The languages list in canonical form, then every deck its languages choose mapped to them. */
    private fun SettingsPatch.withCanonicalLanguages(): SettingsPatch {
        val current = defaults.overlaid(this)
        val languages = normalizeLanguages(
            current.languages,
            current.deckLanguages,
            current.ttsDefaultProvider,
            ttsVoices.allowedVoices(current.ttsProviderConfig),
        )
        return copy(languages = languages, deckLanguages = mapLanguageDecks(deckLanguages.orEmpty(), languages))
    }
}
