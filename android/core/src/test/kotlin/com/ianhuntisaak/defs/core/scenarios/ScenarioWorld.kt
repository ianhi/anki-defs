package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.db.JvmDriverErrors
import kotlinx.coroutines.runBlocking
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.Platform
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.anki.CardTemplate
import com.ianhuntisaak.defs.core.anki.FakeModel
import com.ianhuntisaak.defs.core.anki.FakeNote
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.FakeClock
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.Meter
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.cost.ScriptedSpeech
import com.ianhuntisaak.defs.core.cost.realLimits
import com.ianhuntisaak.defs.core.db.query
import com.ianhuntisaak.defs.core.server.JobTracker
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.server.TEST_TOKEN
import com.ianhuntisaak.defs.core.settings.InMemorySecretStore
import com.ianhuntisaak.defs.core.settings.SecretField
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.settingsJson
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.tts.SpeechRequest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.nio.file.Files
import java.nio.file.Path
import java.util.Base64
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

/**
 * The fake world one scenario runs in: a collection, a scripted provider (zero network), a temp
 * data directory with its own settings file and database, a fresh breaker and an empty usage log.
 * Nothing is shared between worlds, so scenarios cannot affect each other.
 *
 * The services come from [Backend.open], the app's own composition root, with only the provider
 * scripted. A route task that adds a dependency to `ServerDeps` takes it from [backend] in
 * [serverDeps] and nowhere else.
 */
class ScenarioWorld private constructor(
    private val scenario: Scenario,
    private val dataDir: Path,
    private val secrets: InMemorySecretStore,
    private val replies: ArrayDeque<ScriptedReply>,
    private val speech: ScriptedSpeech,
    val transport: FakeTransport,
    val provider: ScriptedProvider,
    private val backend: Backend,
) : AutoCloseable {
    val circuit = backend.circuit
    val usageLog = backend.usageLog
    val settings = backend.settings
    val gateway = backend.gateway

    /** What the app is built from; the one place a route task wires in its dependencies. */
    fun serverDeps() = ServerDeps(
        platform = "android",
        assets = { null },
        backend = backend,
        apiToken = TEST_TOKEN,
        jobTracker = JobTracker.None,
    )

    /** Saves the scenario's settings and opens its breaker, as the scenario's setup asks. */
    fun prepare() {
        scenario.settings?.let(::saveSettings)
        scenario.breaker?.let { tripBreaker(it.trip) }
    }

    /** Every request the provider received, in order. */
    fun aiRequests(): List<ProviderCall> = provider.requests.map { it.facts() }

    /** Every synthesis the speech provider received, in order, as `expectTtsRequests` names them. */
    fun speechRequests(): List<JsonObject> = speech.requests.map { request ->
        buildJsonObject {
            put("provider", request.provider.wire)
            put("text", request.text)
            put("locale", request.locale)
            put("voice", request.voice)
        }
    }

    /** The `usage_log` rows, oldest first, as JSON objects with the columns `expectUsage` names. */
    suspend fun usageRows(): List<JsonObject> = backend.database.read { conn ->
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
        backend.close()
        dataDir.toFile().deleteRecursively()
    }

    /** A server-owned `apiToken` goes straight to the secret store, as only the host may set it. */
    private fun saveSettings(raw: JsonObject) {
        raw["apiToken"]?.let { secrets.write(SecretField.ApiToken, (it as JsonPrimitive).content) }
        runBlocking { settings.save(settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), JsonObject(raw - "apiToken"))) }
    }

    /** Records calls through the real breaker until [window] trips; the limit comes from `limits.json`. */
    private fun tripBreaker(window: TripWindow) {
        val meter = if (scenario.breaker?.meter == BreakerMeter.Tts) Meter.Tts else Meter.Ai
        val name = (if (meter == Meter.Tts) "tts_" else "") + window.name.lowercase()
        val windows = realLimits().let { if (meter == Meter.Tts) it.ttsWindows else it.aiWindows }
        val limit = windows.first { it.name == name }.limit
        repeat(limit) { circuit.recordAndCheck(meter) }
        val tripped = assertFailsWith<AiCircuitTripped.WindowExceeded> { circuit.recordAndCheck(meter) }
        assertEquals(name, tripped.window, "the breaker tripped on a different window")
    }

    companion object {
        /** A world built by the app's own composition root, with the provider scripted. */
        suspend fun create(scenario: Scenario): ScenarioWorld {
            val dataDir = Files.createTempDirectory("scenario-${scenario.name}")
            val secrets = InMemorySecretStore()
            val replies = ArrayDeque(scenario.ai)
            val transport = scenario.anki.toTransport()
            val provider = ScriptedProvider { request -> replies.next(request) }
            val speechReplies = ArrayDeque(scenario.tts)
            val speech = ScriptedSpeech { request -> speechReplies.next(request) }
            val platform = Platform(
                assets = DirectoryAssetSource(File(System.getProperty("defs.repoRoot"))),
                dataDir = dataDir,
                secrets = secrets,
                anki = transport,
                driverErrors = JvmDriverErrors,
                clock = FakeClock(),
            )
            val backend = Backend.open(platform) { parts ->
                with(parts) { Gateway(provider, config, models, prices, circuit, usageLog, limits, ai, clock, speech = speech) }
            }
            return ScenarioWorld(scenario, dataDir, secrets, replies, speech, transport, provider, backend)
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


/** A collection holding the spec's decks, note types and notes, as `scenario_fakes.FakeTransport` seeds it. */
private fun AnkiSpec.toTransport() = FakeTransport(
    decks = decks.toMutableList(),
    models = models.associate { model ->
        model.name to FakeModel(
            fields = model.fields.toMutableList(),
            templates = model.templates.associate { it.name to CardTemplate(it.front, it.back) },
            css = model.css,
            isCloze = model.isCloze,
        )
    }.toMutableMap(),
    notes = notes.map { FakeNote(it.noteId, it.deck, it.model, it.fields, it.tags, it.studied) },
)

/** The next scripted reply for [request]; running out is a scenario error (an unexpected paid call). */
private fun ArrayDeque<ScriptedReply>.next(request: CompletionRequest): CompletionReply =
    when (val reply = removeFirstOrNull() ?: error("no scripted reply left for a ${request.facts().capability} request")) {
        is ScriptedReply.Text -> CompletionReply(reply.text, reply.usage.toRaw())
        is ScriptedReply.Failure -> when (reply.error) {
            ProviderFailure.Http500 -> throw AiRequestException.Rejected(500, "upstream failure")
        }
    }

/** The next scripted clip for [request]; running out is a scenario error (an unexpected paid call). */
private fun ArrayDeque<ScriptedSpeechReply>.next(request: SpeechRequest): ByteArray =
    when (val reply = removeFirstOrNull() ?: error("no scripted TTS reply left for ${request.text}")) {
        is ScriptedSpeechReply.Audio -> Base64.getDecoder().decode(reply.audioBase64)
        is ScriptedSpeechReply.Failure -> when (reply.error) {
            ProviderFailure.Http500 -> throw AiRequestException.Rejected(500, "upstream failure")
        }
    }
