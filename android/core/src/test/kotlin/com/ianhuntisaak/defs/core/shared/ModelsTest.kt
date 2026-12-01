package com.ianhuntisaak.defs.core.shared

import com.ianhuntisaak.defs.core.server.ClientError
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.time.Clock
import kotlin.time.Instant

class ModelsTest {
    private val registry = ModelRegistry.parse(File(System.getProperty("defs.sharedDir"), "data/models.json").readText())

    private class FixedClock(private val instant: Instant) : Clock {
        override fun now() = instant
    }

    @Test
    fun aCapabilityRefusalIsAClientError400NeverA429() {
        val e = assertFailsWith<ClientError> {
            registry.requireCapability("acme/unknown", ModelCapability.Vision, "openRouterVisionModel")
        }
        assertEquals(400, e.status)
    }

    @Test
    fun aListedModelWithoutAPriceIsUnpricedNotFree() {
        val unpriced = ModelRegistry.parse(
            """{"models":[{"id":"a/x","name":"X","capabilities":["text"],"maxOutputTokens":10,"pricing":null}],"defaults":{"text":"a/x"}}""",
        )
        val prices = ModelPrices(unpriced, FixedClock(Instant.fromEpochSeconds(0)))
        assertNull(prices.perMillion("a/x"))
        assertEquals(emptyMap(), prices.current())
    }

    @Test
    fun liveUpdateOverridesAndRecordsWhen() {
        val prices = ModelPrices(registry, FixedClock(Instant.fromEpochSeconds(42)))
        assertNull(prices.updatedAt)
        val id = registry.defaultModel(DefaultModelKind.Text)
        prices.update(mapOf(id to PricePerMillion(1.0, 2.0), "acme/new" to PricePerMillion(3.0, 4.0)))
        assertEquals(PricePerMillion(1.0, 2.0), prices.perMillion(id))
        assertEquals(Instant.fromEpochSeconds(42), prices.updatedAt)
        assertNotNull(prices.current(listOf("acme/new"))["acme/new"])
        assertNull(prices.current()["acme/new"])
    }
}
