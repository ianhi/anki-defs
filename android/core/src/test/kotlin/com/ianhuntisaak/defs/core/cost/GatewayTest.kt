package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionProvider
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.db.Database
import com.ianhuntisaak.defs.core.db.UsageEntry
import com.ianhuntisaak.defs.core.db.UsageLog
import com.ianhuntisaak.defs.core.shared.DefaultModelKind
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.ModelCapabilityError
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import com.ianhuntisaak.defs.core.shared.SharedFiles
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runTest
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.time.Duration.Companion.minutes

/** A provider that answers from a script and counts what reached it. */
private class ScriptedProvider(
    private val reply: suspend (CompletionRequest) -> CompletionReply = { CompletionReply("ok", PRICED) },
) : CompletionProvider {
    val requests = mutableListOf<CompletionRequest>()
    var priceRequests = 0
    var prices: Map<String, PricePerMillion> = mapOf("acme/new" to PricePerMillion(1.0, 2.0))
    var priceFailure: AiRequestException? = null

    override suspend fun complete(request: CompletionRequest, key: ApiKey): CompletionReply {
        requests += request
        return reply(request)
    }

    override suspend fun modelPrices(): Map<String, PricePerMillion> {
        priceRequests++
        priceFailure?.let { throw it }
        return prices
    }

    companion object {
        val PRICED = com.ianhuntisaak.defs.core.cost.RawUsage(100, 0, 20, "google/gemini-3.8-flash", "openrouter", cost = 0.01)
    }
}

private class FakeConfig(var text: String? = null, var vision: String? = null, var key: ApiKey? = ApiKey("sk-secret")) : AiConfig {
    override fun chosenModel(kind: DefaultModelKind) = when (kind) {
        DefaultModelKind.Vision -> vision
        else -> text
    }

    override fun openRouterKey() = key
}

class GatewayTest {
    private val repoRoot = File(System.getProperty("defs.repoRoot"))
    private val shared = SharedFiles.load(DirectoryAssetSource(repoRoot))
    private val clock = FakeClock()
    private val circuit = circuitOn(clock)
    private val config = FakeConfig()
    private val prices = ModelPrices(shared.models, clock)

    private suspend fun <T> withGateway(
        provider: ScriptedProvider,
        block: suspend (Gateway, UsageLog) -> T,
    ): T = Database.open(":memory:", DirectoryAssetSource(repoRoot)).use { db ->
        val log = UsageLog(db, clock)
        block(Gateway(provider, config, shared.models, prices, circuit, log, realLimits(), clock), log)
    }

    private suspend fun UsageLog.rowCount() = totals().lifetime.requestCount

    private val text = CallSpec(Capability.Text, "system", "user")

    @Test
    fun `a call is sent once and its usage recorded once`() = runTest {
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, log ->
            val result = gateway.call(text)
            assertEquals("ok", result.text)
            assertEquals(0.01, result.usage.cost)
            assertEquals(1, provider.requests.size)
            assertEquals(1, log.rowCount())
        }
    }

    @Test
    fun `a coroutine cancelled before the call sends nothing and records nothing`() = runTest {
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, log ->
            val job = launch(start = CoroutineStart.LAZY) { gateway.call(text) }
            job.cancel()
            job.join()
            assertEquals(0, provider.requests.size)
            assertEquals(0, log.rowCount())
            // The breaker was not touched either: it still wants seeding.
            assertEquals(true, circuit.needsSeed)
        }
    }

    @Test
    fun `cancelled during the call, the call completes and its usage is recorded`() = runTest {
        val release = CompletableDeferred<Unit>()
        val started = CompletableDeferred<Unit>()
        val provider = ScriptedProvider { started.complete(Unit); release.await(); CompletionReply("late", ScriptedProvider.PRICED) }
        withGateway(provider) { gateway, log ->
            val job = launch { gateway.call(text) }
            started.await()
            job.cancel()
            release.complete(Unit)
            job.join()
            assertEquals(1, provider.requests.size)
            assertEquals(1, log.rowCount())
        }
    }

    @Test
    fun `a tripped breaker sends nothing and records nothing`() = runTest {
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, log ->
            repeat(realLimits().aiWindows.first().limit) { gateway.call(text) }
            val sent = provider.requests.size
            assertFailsWith<AiCircuitTripped> { gateway.call(text) }
            assertEquals(sent, provider.requests.size)
            assertEquals(sent, log.rowCount())
        }
    }

    @Test
    fun `a latched breaker is rebuilt from the usage log after a restart`() = runTest {
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, log ->
            val hourlyLimit = realLimits().aiWindows.last().limit
            repeat(hourlyLimit) { log.record(UsageEntry(Meter.Ai, "openrouter", "m", 1, 0, 1, cost = null)) }
            assertFailsWith<AiCircuitTripped> { gateway.call(text) }
            assertEquals(0, provider.requests.size)
        }
    }

    @Test
    fun `an unknown price is recorded as unpriced with no cost`() = runTest {
        config.text = "acme/unlisted"
        val provider = ScriptedProvider { CompletionReply("ok", com.ianhuntisaak.defs.core.cost.RawUsage(10, 0, 10, "acme/unlisted", "openrouter")) }
        withGateway(provider) { gateway, log ->
            val result = gateway.call(text)
            assertNull(result.usage.cost)
            assertEquals(false, result.usage.priced)
            assertEquals(1, log.totals().lifetime.unpricedCount)
        }
    }

    @Test
    fun `a failed request records nothing and is not retried`() = runTest {
        val provider = ScriptedProvider { throw AiRequestException.Rejected(500, "boom") }
        withGateway(provider) { gateway, log ->
            assertFailsWith<AiRequestException.Rejected> { gateway.call(text) }
            assertEquals(1, provider.requests.size)
            assertEquals(0, log.rowCount())
        }
    }

    @Test
    fun `a model that cannot serve the capability is refused before the breaker`() = runTest {
        config.vision = shared.models.models.values.first { com.ianhuntisaak.defs.core.shared.ModelCapability.Vision !in it.capabilities }.id
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, _ ->
            val spec = CallSpec(Capability.VisionText, "s", "u", image = ImageInput("AAAA", "image/png"))
            assertFailsWith<ModelCapabilityError> { gateway.call(spec) }
            assertEquals(0, provider.requests.size)
            assertEquals(true, circuit.needsSeed)
        }
    }

    @Test
    fun `a missing key stops the call before the breaker`() = runTest {
        config.key = null
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, _ ->
            assertFailsWith<MissingApiKeyError> { gateway.call(text) }
            assertEquals(0, provider.requests.size)
            assertEquals(true, circuit.needsSeed)
        }
    }

    @Test
    fun `the request carries the chosen model, the model's token cap and its reasoning`() = runTest {
        val flash = shared.models.models.getValue(shared.models.defaultModel(DefaultModelKind.Text))
        val provider = ScriptedProvider()
        withGateway(provider) { gateway, _ ->
            gateway.call(CallSpec(Capability.Json, "s", "u", maxTokens = Int.MAX_VALUE))
            val request = provider.requests.single()
            assertEquals(flash.id, request.model)
            assertEquals(flash.maxOutputTokens, request.maxTokens)
            assertEquals(flash.reasoning, request.reasoning)
            assertEquals(true, request.jsonMode)
        }
    }

    @Test
    fun `stale prices are refreshed once, and a failure waits before the next attempt`() = runTest {
        val provider = ScriptedProvider().apply { priceFailure = AiRequestException.Rejected(503, "down") }
        withGateway(provider) { gateway, _ ->
            gateway.refreshModelPricesIfStale()
            gateway.refreshModelPricesIfStale()
            assertEquals(1, provider.priceRequests)
            clock.current += 6.minutes
            provider.priceFailure = null
            gateway.refreshModelPricesIfStale()
            gateway.refreshModelPricesIfStale()
            assertEquals(2, provider.priceRequests)
            assertEquals(PricePerMillion(1.0, 2.0), prices.perMillion("acme/new"))
        }
    }
}
