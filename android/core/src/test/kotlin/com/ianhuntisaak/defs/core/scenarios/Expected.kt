package com.ianhuntisaak.defs.core.scenarios

import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/** A scenario file that does not follow the format (`shared/DOCS/conformance.md`). */
class ScenarioFormatError(message: String) : IllegalArgumentException(message)

/** What `{"$any": …}` accepts. */
enum class AnyKind(val wire: String) {
    Text("string"),
    Numeric("number"),
    Id("id");

    companion object {
        fun of(wire: String?): AnyKind? = entries.firstOrNull { it.wire == wire }
    }
}

/**
 * An expected JSON value inside `body`, `bodySubset`, `events` or `expectUsage`: a literal, or a
 * matcher standing in for a value. Parsed once from the scenario file; any other `$` object is a
 * [ScenarioFormatError].
 */
@Serializable(with = ExpectedSerializer::class)
sealed interface Expected {
    /** A scalar (string, number, boolean or null), compared like a fixture value. */
    data class Scalar(val value: JsonPrimitive) : Expected

    /** An object compared by key set (a subset when the comparison asks for it). */
    data class Fields(val fields: Map<String, Expected>) : Expected

    /** A list compared by position and length. */
    data class Items(val items: List<Expected>) : Expected

    /** `{"$any": kind}`. */
    data class AnyValue(val kind: AnyKind) : Expected

    /** `{"$ignore": true}`: any value, but the key must still be present. */
    data object Ignore : Expected

    companion object {
        fun parse(element: JsonElement): Expected = when (element) {
            is JsonPrimitive -> Scalar(element)
            is JsonArray -> Items(element.map(::parse))
            is JsonObject -> parseObject(element)
        }

        private fun parseObject(obj: JsonObject): Expected {
            if (obj.keys.none { it.startsWith("$") }) return Fields(obj.mapValues { parse(it.value) })
            val any = (obj["\$any"] as? JsonPrimitive)?.contentOrNull?.let(AnyKind::of)
            val ignore = (obj["\$ignore"] as? JsonPrimitive)?.booleanOrNull == true
            return when {
                obj.keys == setOf("\$any") && any != null -> AnyValue(any)
                obj.keys == setOf("\$ignore") && ignore -> Ignore
                else -> throw ScenarioFormatError("not a matcher: $obj")
            }
        }
    }
}

/** Reads any JSON value into an [Expected]; scenarios are only ever decoded, never written. */
object ExpectedSerializer : KSerializer<Expected> {
    override val descriptor: SerialDescriptor = JsonElement.serializer().descriptor

    override fun deserialize(decoder: Decoder): Expected =
        Expected.parse((decoder as JsonDecoder).decodeJsonElement())

    override fun serialize(encoder: Encoder, value: Expected) =
        throw UnsupportedOperationException("scenarios are read-only")
}
