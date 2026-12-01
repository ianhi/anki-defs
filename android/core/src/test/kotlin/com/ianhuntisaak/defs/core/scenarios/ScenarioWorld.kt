package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.anki.NoteTypeCatalog
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.conformance.SettingsFixtures
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.AiConfig
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.cost.FakeClock
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.Meter
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.cost.circuitOn
import com.ianhuntisaak.defs.core.cost.realLimits
import com.ianhuntisaak.defs.core.db.Database
import com.ianhuntisaak.defs.core.db.UsageLog
import com.ianhuntisaak.defs.core.db.query
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.settings.InMemorySecretStore
import com.ianhuntisaak.defs.core.settings.JsonFileSettingsStore
import com.ianhuntisaak.defs.core.settings.SecretField
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.SettingsService
import com.ianhuntisaak.defs.core.settings.settingsJson
import com.ianhuntisaak.defs.core.shared.DefaultModelKind
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.SharedFiles
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.nio.file.Files
import java.nio.file.Path
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

/**
 * The fake world one scenario runs in: a collection, a scripted provider (zero network), a temp
 * data directory with its own settings file and database, a fresh breaker and an empty usage log.
 * Nothing is shared between worlds, so scenarios cannot affect each other.
 *
 * Every dependency a scenario needs is built here and handed to the app by [serverDeps]. A route
 * task that adds a dependency to `ServerDeps` (M11 settings and usage, M12 the engine's other
 * services, M13 the gateway) adds it to [serverDeps] and nowhere else.
 */
class ScenarioWorld private constructor(
    private val scenario: Scenario,
    private val dataDir: Path,
    private val database: Database,
) : AutoCloseable {
    private val repoRoot = File(System.getProperty("defs.repoRoot"))
    private val clock = FakeClock()
    private val secrets = InMemorySecretStore()
    private val replies = ArrayDeque(scenario.ai)

    val transport: FakeTransport = scenario.anki.toTransport()
    val circuit = circuitOn(clock)
    val usageLog = UsageLog(database, clock)
    val settings = SettingsService(
        JsonFileSettingsStore(dataDir.resolve("settings.json")),
        secrets,
        SettingsFixtures.defaults,
        SettingsFixtures.story,
        SettingsFixtures.ttsVoices,
    )
    val provider = ScriptedProvider(::nextReply)

    private val shared = SharedFiles.load(DirectoryAssetSource(repoRoot))
    val gateway = Gateway(
        provider, SettingsAiConfig(settings), shared.models, ModelPrices(shared.models, clock),
        circuit, usageLog, realLimits(), clock,
    )

    /** What the app is built from; the one place a route task wires in its dependencies. */
    fun serverDeps() = ServerDeps(
        platform = "android",
        assets = { null },
        anki = AnkiEngine(
            transport,
            NoteTypeCatalog.parse(shared.data(DataFile.NoteTypes)),
            LanguageResolver(shared.languages),
            WordCacheStore(database),
            settings::settings,
            clock,
        ),
    )

    /** Saves the scenario's settings and opens its breaker, as the scenario's setup asks. */
    fun prepare() {
        scenario.settings?.let(::saveSettings)
        scenario.breaker?.let { tripBreaker(it.trip) }
    }

    /** Every request the provider received, in order. */
    fun aiRequests(): List<ProviderCall> = provider.requests.map { it.facts() }

    /** The `usage_log` rows, oldest first, as JSON objects with the columns `expectUsage` names. */
    suspend fun usageRows(): List<JsonObject> = database.read { conn ->
        conn.query(
            "SELECT meter, provider, model, inputTokens, cachedInputTokens, outputTokens, cost, priced FROM usage_log ORDER BY id",
        ) { row ->
            buildJsonObject {
                put("meter", row.getText(0))
                put("provider", row.getText(1))
                put("model", row.getText(2))
                put("inputTokens", row.getLong(3))
                put("cachedInputTokens", row.getLong(4))
                put("outputTokens", row.getLong(5))
                put("cost", row.getDouble(6))
                put("priced", row.getLong(7) != 0L)
            }
        }
    }

    override fun close() {
        database.close()
        dataDir.toFile().deleteRecursively()
    }

    private fun nextReply(request: CompletionRequest): CompletionReply =
        when (val reply = replies.removeFirstOrNull() ?: error("no scripted reply left for a ${request.facts().capability} request")) {
            is ScriptedReply.Text -> CompletionReply(reply.text, reply.usage.toRaw())
            is ScriptedReply.Failure -> when (reply.error) {
                ProviderFailure.Http500 -> throw AiRequestException.Rejected(500, "upstream failure")
            }
        }

    /** A server-owned `apiToken` goes straight to the secret store, as only the host may set it. */
    private fun saveSettings(raw: JsonObject) {
        raw["apiToken"]?.let { secrets.write(SecretField.ApiToken, (it as JsonPrimitive).content) }
        settings.save(settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), JsonObject(raw - "apiToken")))
    }

    /** Records calls through the real breaker until [window] trips; the limit comes from `limits.json`. */
    private fun tripBreaker(window: TripWindow) {
        val name = window.name.lowercase()
        val limit = realLimits().aiWindows.first { it.name == name }.limit
        repeat(limit) { circuit.recordAndCheck(Meter.Ai) }
        val tripped = assertFailsWith<AiCircuitTripped.WindowExceeded> { circuit.recordAndCheck(Meter.Ai) }
        assertEquals(name, tripped.window, "the breaker tripped on a different window")
    }

    companion object {
        suspend fun create(scenario: Scenario): ScenarioWorld {
            val dataDir = Files.createTempDirectory("scenario-${scenario.name}")
            val database = Database.open(
                dataDir.resolve("session.db").toString(),
                DirectoryAssetSource(File(System.getProperty("defs.repoRoot"))),
            )
            return ScenarioWorld(scenario, dataDir, database)
        }
    }
}

/** One request as the provider saw it: what `expectAiRequests` compares. */
data class ProviderCall(val capability: String, val system: String, val user: String)

private fun CompletionRequest.facts() = ProviderCall(
    capability = when {
        image != null && jsonMode -> "vision_json"
        image != null -> "vision_text"
        jsonMode -> "json"
        else -> "text"
    },
    system = system,
    user = user,
)

/** The gateway's view of the settings: the chosen models and the saved key. */
private class SettingsAiConfig(private val settings: SettingsService) : AiConfig {
    override fun chosenModel(kind: DefaultModelKind): String? = with(settings.settings()) {
        when (kind) {
            DefaultModelKind.Vision -> openRouterVisionModel
            else -> openRouterModel
        }
    }

    // A paid scenario saves its own (fake) key, so both backends see the same settings.
    override fun openRouterKey(): ApiKey? = settings.settings().openRouterApiKey.takeIf { it.isNotEmpty() }?.let(::ApiKey)
}

private fun AnkiSpec.toTransport(): FakeTransport {
    check(models.isEmpty() && notes.isEmpty()) { "FakeTransport cannot be seeded with models or notes yet (M8, M12)" }
    return FakeTransport(decks.toMutableList())
}
