package com.ianhuntisaak.defs.core.shared

import kotlinx.serialization.json.Json

/** Files in `shared/data` that other domains parse themselves; [SharedFiles.data] hands out their text. */
enum class DataFile(val file: String) {
    NoteTypes("note-types.json"),
    SettingsFields("settings-fields.json"),
    TextKinds("text-kinds.json"),
    TtsModels("tts-models.json"),
    TtsProviders("tts-providers.json"),
}

/** A bundled file is missing or malformed: the app cannot work, so loading fails at startup. */
class SharedDataException(message: String, cause: Throwable? = null) : IllegalStateException(message, cause)

/**
 * Everything under `shared/` the backend reads, loaded once and immutable (so safe to share
 * across threads). APK assets never change: there is no reload and no per-request pinning.
 * Matches `shared_files.SharedFiles`, plus the model registry (`models.py`).
 */
class SharedFiles(
    val prompts: Map<PromptKey, PromptTemplate>,
    val variables: PromptVariables,
    val models: ModelRegistry,
    /** File-backed language definitions, keyed by code. */
    val languages: Map<String, LanguageDefinition>,
    val limits: Limits,
    private val dataTexts: Map<DataFile, String>,
) {
    fun prompt(key: PromptKey): PromptTemplate = prompts.getValue(key)

    /** The raw JSON text of [file], for the domain that owns its format. */
    fun data(file: DataFile): String = dataTexts.getValue(file)

    /** See [fileLanguage]. */
    fun fileLanguage(code: String): LanguageDefinition? = languages.fileLanguage(code)

    companion object {
        private const val DATA = "shared/data"
        private const val PROMPTS = "shared/prompts"
        private const val LANGUAGES = "shared/languages"

        /** Reads and validates every file; throws [SharedDataException] naming the first bad one. */
        fun load(assets: AssetSource): SharedFiles {
            val models = assets.parse("$DATA/models.json", ModelRegistry::parse)
            DefaultModelKind.entries.forEach {
                check(it in models.defaults) { "models.json has no default ${it.name.lowercase()} model" }
            }
            return SharedFiles(
                prompts = PromptKey.entries.associateWith { assets.decode<PromptTemplate>("$PROMPTS/${it.file}") },
                variables = assets.decode("$PROMPTS/$PROMPT_VARIABLES_FILE"),
                models = models,
                languages = loadLanguages(assets),
                limits = assets.parse("$DATA/limits.json", Limits::parse),
                dataTexts = DataFile.entries.associateWith { assets.text("$DATA/${it.file}") },
            )
        }

        private fun loadLanguages(assets: AssetSource): Map<String, LanguageDefinition> {
            val files = assets.list(LANGUAGES).filter { it.endsWith(".json") }
            if (files.isEmpty()) throw SharedDataException("No language files in $LANGUAGES")
            return files.map { assets.decode<LanguageDefinition>("$LANGUAGES/$it") }.associateBy { it.code }
        }

        private fun AssetSource.text(path: String): String =
            readText(path) ?: throw SharedDataException("Bundled file missing: $path")

        private inline fun <reified T> AssetSource.decode(path: String): T = parse(path) { Json.decodeFromString<T>(it) }

        /** [parse] over the file's text; malformed content (reported as `IllegalArgumentException`) names the file. */
        private fun <T> AssetSource.parse(path: String, parse: (String) -> T): T =
            try {
                parse(text(path))
            } catch (e: IllegalArgumentException) {
                throw SharedDataException("Invalid bundled file $path: ${e.message}", e)
            }
    }
}
