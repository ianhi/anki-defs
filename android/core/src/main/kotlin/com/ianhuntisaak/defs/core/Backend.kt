package com.ianhuntisaak.defs.core

import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.AnkiTransport
import com.ianhuntisaak.defs.core.anki.NoteTypeCatalog
import com.ianhuntisaak.defs.core.cost.AiBreakerLimits
import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.AiConfig
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.db.Database
import com.ianhuntisaak.defs.core.db.DriverErrors
import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.db.LanguageLexicon
import com.ianhuntisaak.defs.core.db.SessionCards
import com.ianhuntisaak.defs.core.db.TextFiles
import com.ianhuntisaak.defs.core.db.TextsStore
import com.ianhuntisaak.defs.core.db.UsageLog
import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.reader.LemmaIndex
import com.ianhuntisaak.defs.core.settings.JsonFileSettingsStore
import com.ianhuntisaak.defs.core.settings.SecretStore
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.settings.SettingsAiConfig
import com.ianhuntisaak.defs.core.settings.SettingsService
import com.ianhuntisaak.defs.core.settings.StoryLimits
import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog
import com.ianhuntisaak.defs.core.shared.AssetSource
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.AiLimits
import com.ianhuntisaak.defs.core.shared.ModelRegistry
import com.ianhuntisaak.defs.core.shared.SharedDataException
import com.ianhuntisaak.defs.core.shared.SharedFiles
import com.ianhuntisaak.defs.core.shared.readText
import com.ianhuntisaak.defs.core.tts.Speech
import com.ianhuntisaak.defs.core.tts.SpeechCache
import com.ianhuntisaak.defs.core.tts.TtsProviders
import java.nio.file.Files
import java.nio.file.Path
import kotlin.time.Clock

/** What a host supplies: the platform's I/O. Everything else is built by [Backend.open]. */
class Platform(
    /** Bundled `shared/…` (and `web/…`) files. */
    val assets: AssetSource,
    /** Private directory for `settings.json` and `session.db`. */
    val dataDir: Path,
    val secrets: SecretStore,
    val anki: AnkiTransport,
    val clock: Clock = Clock.System,
    /** Turns the SQLite driver's exceptions into [StorageError] (see [DriverErrors]). */
    val driverErrors: DriverErrors,
    /** Hears about a usage row or breaker seed that could not be stored; the host logs it. */
    val onStorageError: (StorageError) -> Unit = {},
)

/** The pieces a [Gateway] is built from; a test swaps the real provider for a scripted one here. */
class GatewayParts(
    val config: AiConfig,
    val models: ModelRegistry,
    val prices: ModelPrices,
    val circuit: AiCircuit,
    val usageLog: UsageLog,
    val limits: AiBreakerLimits,
    val ai: AiLimits,
    val clock: Clock,
    val onStorageError: (StorageError) -> Unit,
)

/**
 * Every backend service, built once from a [Platform] (the composition root; `main.py` and the
 * add-on's `server/app.py` play this part in Python). Each service exists exactly once, so the
 * breaker, the usage log and the settings lock are shared by every route.
 */
class Backend private constructor(
    val shared: SharedFiles,
    val settings: SettingsService,
    val database: Database,
    val usageLog: UsageLog,
    val sessionCards: SessionCards,
    val texts: TextsStore,
    val lexicon: LanguageLexicon,
    val lemmaIndex: LemmaIndex,
    val circuit: AiCircuit,
    val prices: ModelPrices,
    val gateway: Gateway,
    val ai: Ai,
    val prompts: PromptBuilder,
    val languages: LanguageResolver,
    val anki: AnkiEngine,
    val speech: Speech,
) : AutoCloseable {
    override fun close() = database.close()

    companion object {
        const val SETTINGS_FILE = "settings.json"
        private const val DATABASE_FILE = "session.db"
        const val FILES_DIR = "files"
        const val SPEECH_CACHE_DIR = "tts-cache"
        private const val DEFAULT_SETTINGS = "shared/defaults/settings.json"

        /** Loads the bundled files, opens the database and wires every service. */
        suspend fun open(
            platform: Platform,
            newGateway: (GatewayParts) -> Gateway = { it.openRouterGateway() },
        ): Backend {
            val clock = platform.clock
            val shared = SharedFiles.load(platform.assets)
            val limits = shared.limits
            val ttsModels = TtsVoiceCatalog.parse(shared.data(DataFile.TtsModels))
            val defaults = platform.assets.readText(DEFAULT_SETTINGS)
                ?: throw SharedDataException("Bundled file missing: $DEFAULT_SETTINGS")
            Files.createDirectories(platform.dataDir)

            val settings = SettingsService(
                JsonFileSettingsStore(platform.dataDir.resolve(SETTINGS_FILE)),
                platform.secrets,
                Settings.parseDefaults(defaults),
                limits.story,
                ttsModels,
            )
            val database = Database.open(platform.dataDir.resolve(DATABASE_FILE).toString(), platform.assets, platform.driverErrors)
            val usageLog = UsageLog(database, clock)
            val circuit = AiCircuit(limits.aiBreaker, ttsModels.maxPricePerChar, clock)
            val prices = ModelPrices(shared.models, clock)
            val gateway = newGateway(
                GatewayParts(SettingsAiConfig(settings), shared.models, prices, circuit, usageLog, limits.aiBreaker, limits.ai, clock, platform.onStorageError),
            )
            val languages = LanguageResolver(shared.languages)
            val lexicon = LanguageLexicon(database)
            val ai = Ai(gateway, limits.ai)
            val prompts = PromptBuilder(shared)
            val lemmaIndex = LemmaIndex(lexicon, ai, prompts, circuit, limits.aiBreaker, limits.lemmaIndex, clock)
            val texts = TextsStore(database, TextFiles(platform.dataDir.resolve(FILES_DIR)), clock)
            // A process killed between saving a file and writing its row leaves the file; sweep it now.
            texts.removeUnreferencedFiles()
            val speech = Speech(
                gateway, settings::settings, TtsProviders(shared.data(DataFile.TtsProviders), ttsModels), shared.languages, languages,
                SpeechCache(platform.dataDir.resolve(SPEECH_CACHE_DIR), limits.tts.cacheMaxBytes), limits.tts,
            )
            return Backend(
                shared = shared,
                settings = settings,
                database = database,
                usageLog = usageLog,
                sessionCards = SessionCards(database),
                texts = texts,
                lexicon = lexicon,
                lemmaIndex = lemmaIndex,
                circuit = circuit,
                prices = prices,
                gateway = gateway,
                ai = ai,
                prompts = prompts,
                languages = languages,
                anki = AnkiEngine(
                    platform.anki,
                    NoteTypeCatalog.parse(shared.data(DataFile.NoteTypes)),
                    languages,
                    WordCacheStore(database),
                    limits.wordCache,
                    lexicon,
                    settings::settings,
                    clock,
                    speech,
                ),
                speech = speech,
            )
        }

        private fun GatewayParts.openRouterGateway() =
            Gateway.openRouter(config, models, prices, circuit, usageLog, limits, ai, clock, onStorageError)
    }
}
