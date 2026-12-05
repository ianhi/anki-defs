package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.FakeClock
import com.ianhuntisaak.defs.core.cost.Meter
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.SeedRow
import com.ianhuntisaak.defs.core.cost.BreakerStatus
import com.ianhuntisaak.defs.core.cost.circuitOn
import com.ianhuntisaak.defs.core.cost.instantAt
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerialName
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonClassDiscriminator
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.put
import kotlin.time.Duration.Companion.seconds

/**
 * Drives the breaker through a timeline fixture (`ai_circuit.timeline`; format in
 * `python-server/tests/conformance/timelines.py`): each step sets the fake clock to its `at`, and
 * yields one outcome.
 */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
@JsonClassDiscriminator("op")
private sealed interface Step {
    @Serializable
    @SerialName("call")
    data class Call(val at: Double, val meter: Meter = Meter.Ai, val units: Int = 0, val plan: String? = null) : Step

    @Serializable
    @SerialName("repeat")
    data class Repeat(val at: Double, val count: Int, val every: Double, val call: CallFields) : Step

    @Serializable
    @SerialName("declare")
    data class Declare(val at: Double, val name: String, val calls: Int, val label: String) : Step

    @Serializable
    @SerialName("close")
    data class Close(val name: String) : Step

    @Serializable
    @SerialName("seed")
    data class Seed(val at: Double, val rows: List<List<JsonElement>>) : Step

    @Serializable
    @SerialName("reset")
    data object Reset : Step

    @Serializable
    @SerialName("status")
    data class Status(val at: Double) : Step
}

@Serializable
private data class CallFields(val meter: Meter = Meter.Ai, val units: Int = 0, val plan: String? = null)

@Serializable
private data class Timeline(val steps: List<Step>)

private val json = Json { ignoreUnknownKeys = false }

fun runTimeline(input: JsonElement): JsonElement {
    val clock = FakeClock()
    val circuit = circuitOn(clock)
    val plans = mutableMapOf<String, Plan>()

    fun call(at: Double, fields: CallFields): JsonElement {
        clock.current = instantAt(at)
        return try {
            circuit.recordAndCheck(fields.meter, fields.plan?.let(plans::getValue), fields.units)
            JsonPrimitive("ok")
        } catch (e: AiCircuitTripped.PlanExhausted) {
            exhausted(e)
        } catch (e: AiCircuitTripped.WindowExceeded) {
            tripped(e)
        }
    }

    fun run(step: Step): JsonElement = when (step) {
        is Step.Call -> call(step.at, CallFields(step.meter, step.units, step.plan))
        is Step.Repeat -> runLength((0 until step.count).map { call(step.at + it * step.every, step.call) })
        is Step.Declare -> {
            clock.current = instantAt(step.at)
            try {
                plans[step.name] = circuit.declarePlan(step.calls, step.label)
                JsonPrimitive("ok")
            } catch (e: AiCircuitTripped.PlanRefused) {
                refused(e)
            } catch (e: AiCircuitTripped.WindowExceeded) {
                tripped(e)
            }
        }
        is Step.Close -> { circuit.closePlan(plans.getValue(step.name)); JsonPrimitive("ok") }
        is Step.Seed -> {
            clock.current = instantAt(step.at)
            // A usage row of a meter the breaker does not know is not counted.
            circuit.seed(
                step.rows.mapNotNull { (meter, age, cost) ->
                    Meter.entries.firstOrNull { it.wire == meter.str() }?.let { SeedRow(it, age.num().seconds, cost.num()) }
                },
            )
            JsonPrimitive("ok")
        }
        Step.Reset -> { circuit.reset(); JsonPrimitive("ok") }
        is Step.Status -> {
            clock.current = instantAt(step.at)
            json.encodeToJsonElement(BreakerStatus.serializer(), circuit.status())
        }
    }

    return JsonArray(json.decodeFromJsonElement<Timeline>(input).steps.map(::run))
}

private fun JsonElement.str() = (this as JsonPrimitive).content
private fun JsonElement.num() = (this as JsonPrimitive).content.toDouble()

private fun tripped(e: AiCircuitTripped.WindowExceeded) = obj(
    "tripped" to buildJsonObject {
        put("window", e.window)
        put("unit", e.unit.wire)
        put("count", e.count)
        put("limit", e.limit)
        put("seconds", e.span.inWholeMilliseconds / 1000.0)
        put("retryAfter", e.retryAfter)
        put("latched", e.latched)
    },
)

private fun refused(e: AiCircuitTripped.PlanRefused) = obj(
    "refused" to buildJsonObject {
        put("window", e.window)
        put("requested", e.requested)
        put("available", e.available)
        put("limit", e.limit)
        put("seconds", e.span.inWholeMilliseconds / 1000.0)
        put("retryAfter", e.wait?.inWholeMilliseconds?.div(1000.0))
    },
)

private fun exhausted(e: AiCircuitTripped.PlanExhausted) = obj(
    "exhausted" to buildJsonObject {
        put("label", e.label)
        put("declared", e.declared)
    },
)

private fun obj(entry: Pair<String, JsonElement>) = JsonObject(mapOf(entry))

private fun runLength(outcomes: List<JsonElement>): JsonElement {
    val runs = mutableListOf<Pair<JsonElement, Int>>()
    for (outcome in outcomes) {
        if (runs.isNotEmpty() && runs.last().first == outcome) runs[runs.lastIndex] = outcome to runs.last().second + 1
        else runs += outcome to 1
    }
    return JsonArray(runs.map { (outcome, times) -> buildJsonObject { put("outcome", outcome); put("times", times) } })
}
