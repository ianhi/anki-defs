package com.ianhuntisaak.defs.core.cost

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import kotlin.time.Clock
import kotlin.time.Duration.Companion.seconds
import kotlin.time.Instant

/** A clock the test moves by hand. */
class FakeClock(var current: Instant = Instant.fromEpochSeconds(1_000)) : Clock {
    override fun now(): Instant = current
}

private val sharedDir = File(System.getProperty("defs.sharedDir"))

/** The real `shared/data/limits.json`, so no test restates a threshold. */
fun realLimits(): AiBreakerLimits = parseAiBreakerLimits(File(sharedDir, "data/limits.json").readText())

@Serializable
private class TtsModels(val models: List<Model>) {
    @Serializable
    class Model(val pricePerChar: Double)
}

private val ttsJson = Json { ignoreUnknownKeys = true }

/** The registry's highest TTS price per character, from the real `shared/data/tts-models.json`. */
fun realMaxTtsPricePerChar(): Double =
    ttsJson.decodeFromString<TtsModels>(File(sharedDir, "data/tts-models.json").readText())
        .models.maxOf { it.pricePerChar }

fun circuitOn(clock: Clock) = AiCircuit(realLimits(), realMaxTtsPricePerChar(), clock)

/** Seconds since the epoch as an [Instant], to the nanosecond. */
fun instantAt(seconds: Double): Instant = Instant.fromEpochSeconds(0) + seconds.seconds
