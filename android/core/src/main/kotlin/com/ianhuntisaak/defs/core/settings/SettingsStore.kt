package com.ianhuntisaak.defs.core.settings

import java.io.IOException
import java.nio.file.Files
import java.nio.file.NoSuchFileException
import java.nio.file.Path
import java.nio.file.StandardCopyOption
import kotlinx.serialization.SerializationException

/** Where the non-secret settings are kept. I/O only: every rule is in [SettingsService]. */
interface SettingsStore {
    /** What has been stored; empty when nothing is stored yet. */
    fun read(): SettingsPatch

    fun write(stored: SettingsPatch)
}

/** Where secrets are kept (the Android Keystore in the app, a map in tests). I/O only. */
interface SecretStore {
    fun read(field: SecretField): String?

    /** Stores [value], or deletes the secret when it is null. */
    fun write(field: SecretField, value: String?)
}

/**
 * [SettingsStore] over one JSON file. A missing or unparseable file reads as empty; a write goes to
 * a temporary file beside it that is then moved into place, so a reader or a crash never meets a
 * half-written file. A write first moves an unparseable file aside to the first free
 * `<name>.unreadable-<n>`, so a save never replaces settings it could not read. Matches
 * `settings._FileStore`.
 */
class JsonFileSettingsStore(private val file: Path) : SettingsStore {
    override fun read(): SettingsPatch =
        try {
            settingsJson.decodeFromString(Files.readString(file))
        } catch (_: NoSuchFileException) {
            SettingsPatch()
        } catch (_: SerializationException) {
            SettingsPatch()
        }

    @Throws(IOException::class)
    override fun write(stored: SettingsPatch) {
        val tmp = file.resolveSibling("${file.fileName}.tmp")
        Files.createDirectories(file.toAbsolutePath().parent)
        setAsideIfUnreadable()
        Files.writeString(tmp, settingsJson.encodeToString(SettingsPatch.serializer(), stored))
        Files.move(tmp, file, StandardCopyOption.ATOMIC_MOVE)
    }

    private fun setAsideIfUnreadable() {
        try {
            settingsJson.decodeFromString<SettingsPatch>(Files.readString(file))
            return
        } catch (_: NoSuchFileException) {
            return
        } catch (_: SerializationException) {
            // unreadable: kept below
        }
        val aside = generateSequence(1) { it + 1 }
            .map { file.resolveSibling("${file.fileName}.unreadable-$it") }
            .first { Files.notExists(it) }
        Files.move(file, aside)
    }
}
