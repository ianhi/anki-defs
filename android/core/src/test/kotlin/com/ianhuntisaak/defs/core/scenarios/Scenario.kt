package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.cost.RawUsage
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonContentPolymorphicSerializer
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject

// The typed form of a route scenario (`shared/conformance/routes/*.json`, format in
// `shared/DOCS/conformance.md`). Decoding is strict: an unknown key anywhere is an error.

/** One scenario file: the fake world to build, the steps to run, and what must have happened. */
@Serializable
data class Scenario(
    val name: String,
    val description: String,
    val comment: String? = null,
    /** Saved through the settings service before the first step (the one place raw JSON is kept). */
    val settings: JsonObject? = null,
    val anki: AnkiSpec = AnkiSpec(),
    val ai: List<ScriptedReply> = emptyList(),
    /** What the scripted speech provider does on each synthesis, in order. */
    val tts: List<ScriptedSpeechReply> = emptyList(),
    val breaker: BreakerSpec? = null,
    val steps: List<Step>,
    /** Absent means none: a scenario that lists no AI requests asserts there were zero. */
    val expectAiRequests: List<ExpectedAiRequest> = emptyList(),
    /** Absent means none, as for [expectAiRequests]. */
    val expectTtsRequests: List<ExpectedSpeechRequest> = emptyList(),
    val expectUsage: List<ExpectedUsageRow> = emptyList(),
) {
    init {
        require(steps.isNotEmpty()) { "needs at least one step" }
    }
}

@Serializable
data class AnkiSpec(
    val decks: List<String> = emptyList(),
    val models: List<ModelSpec> = emptyList(),
    val notes: List<NoteSpec> = emptyList(),
)

@Serializable
data class ModelSpec(
    val name: String,
    val fields: List<String>,
    val templates: List<TemplateSpec>,
    val css: String = "",
    val isCloze: Boolean = false,
)

@Serializable
data class TemplateSpec(val name: String, val front: String, val back: String)

@Serializable
data class NoteSpec(
    val noteId: Long,
    val deck: String,
    val model: String,
    val fields: Map<String, String>,
    val tags: List<String> = emptyList(),
    /** Whether the note has left the new queue. */
    val studied: Boolean = false,
)

/** What the scripted provider does on its next request. */
@Serializable(with = ScriptedReplySerializer::class)
sealed interface ScriptedReply {
    @Serializable
    data class Text(val text: String, val usage: ScriptedUsage) : ScriptedReply

    @Serializable
    data class Failure(val error: ProviderFailure) : ScriptedReply
}

enum class ProviderFailure {
    @SerialName("http_500") Http500,
}

/** The provider's raw usage; a count the scenario leaves out stays unreported. */
@Serializable
data class ScriptedUsage(
    val inputTokens: Long? = null,
    val cachedInputTokens: Long? = null,
    val outputTokens: Long? = null,
    val provider: String? = null,
    val model: String? = null,
    val cost: Double? = null,
) {
    fun toRaw() = RawUsage(inputTokens, cachedInputTokens, outputTokens, model, provider, cost)
}

/** A reply with an `error` key is a failure, anything else a text reply. */
object ScriptedReplySerializer : JsonContentPolymorphicSerializer<ScriptedReply>(ScriptedReply::class) {
    override fun selectDeserializer(element: JsonElement): DeserializationStrategy<ScriptedReply> =
        if ("error" in element.jsonObject) ScriptedReply.Failure.serializer() else ScriptedReply.Text.serializer()
}

/** `{"trip": "short", "meter": "tts"}`: opens that meter's breaker (default `ai`) before the first step. */
@Serializable
data class BreakerSpec(val trip: TripWindow, val meter: BreakerMeter = BreakerMeter.Ai)

enum class BreakerMeter {
    @SerialName("ai") Ai,
    @SerialName("tts") Tts,
}

/** What the scripted speech provider does on its next synthesis. */
@Serializable(with = ScriptedSpeechReplySerializer::class)
sealed interface ScriptedSpeechReply {
    @Serializable
    data class Audio(val audioBase64: String) : ScriptedSpeechReply

    @Serializable
    data class Failure(val error: ProviderFailure) : ScriptedSpeechReply
}

object ScriptedSpeechReplySerializer : JsonContentPolymorphicSerializer<ScriptedSpeechReply>(ScriptedSpeechReply::class) {
    override fun selectDeserializer(element: JsonElement): DeserializationStrategy<ScriptedSpeechReply> =
        if ("error" in element.jsonObject) ScriptedSpeechReply.Failure.serializer() else ScriptedSpeechReply.Audio.serializer()
}

/** One synthesis as the provider's seam sees it; [voice] is null when the model's default is meant. */
@Serializable
data class ExpectedSpeechRequest(val provider: Expected, val text: Expected, val locale: Expected, val voice: Expected)

enum class TripWindow {
    @SerialName("short") Short;
}

@Serializable
data class Step(
    val name: String,
    val request: ScenarioRequest,
    val expect: StepExpectation,
    /** Variable name to dotted path into the JSON response (list items by index), filled into later requests and this step's `expect` as `{{name}}`. */
    val capture: Map<String, String> = emptyMap(),
)

enum class Method { GET, POST, PUT, PATCH, DELETE }

@Serializable
data class ScenarioRequest(
    val method: Method,
    val path: String,
    /** The JSON body, sent as written. */
    val json: JsonElement? = null,
    val multipart: Multipart? = null,
) {
    init {
        require(json == null || multipart == null) { "json and multipart are exclusive" }
    }
}

@Serializable
data class Multipart(val fields: Map<String, String> = emptyMap(), val files: List<UploadedFile> = emptyList())

@Serializable
data class UploadedFile(val field: String, val filename: String, val contentBase64: String)

/**
 * The response a step demands: a status and exactly one of [body], [bodySubset], [events], or
 * [contentType] with the exact bytes [bodyBase64] (a file).
 */
@Serializable
data class StepExpectation(
    val status: Expected,
    val body: Expected? = null,
    val bodySubset: Expected? = null,
    /** Top-level keys the JSON body must not have. */
    val bodyAbsent: List<String> = emptyList(),
    val events: List<ExpectedEvent>? = null,
    val contentType: String? = null,
    val bodyBase64: String? = null,
) {
    init {
        require(listOfNotNull(body, bodySubset, events, bodyBase64).size == 1) {
            "needs exactly one of body/bodySubset/events/bodyBase64"
        }
        require((contentType == null) == (bodyBase64 == null)) { "contentType and bodyBase64 go together" }
        require(bodyAbsent.isEmpty() || body != null || bodySubset != null) { "bodyAbsent needs a JSON body" }
    }
}

/** What [StepExpectation] demands, once its `{{name}}` variables are filled in. */
sealed interface ExpectedResponse {
    data class Json(val body: Expected, val subset: Boolean, val absent: List<String>) : ExpectedResponse
    data class EventStream(val events: List<ExpectedEvent>) : ExpectedResponse

    /** A non-JSON answer: its media type (without parameters) and exact bytes. */
    data class File(val contentType: String, val bytes: ByteArray) : ExpectedResponse
}

/** One SSE event, `{"type", "data"}`. */
@Serializable
data class ExpectedEvent(val type: Expected, val data: Expected)

/**
 * One provider call, as the provider's seam sees it. The purpose a scenario may name is not
 * visible there (`CallSpec` has none), so only capability and prompts are compared.
 */
@Serializable
data class ExpectedAiRequest(
    val purpose: String,
    val capability: String,
    val system: PromptText,
    val user: PromptText,
)

/** One `usage_log` row, oldest first; every column is required. */
@Serializable
data class ExpectedUsageRow(
    val meter: Expected,
    val provider: Expected,
    val model: Expected,
    val inputTokens: Expected,
    val cachedInputTokens: Expected,
    val outputTokens: Expected,
    val cost: Expected,
    val priced: Expected,
)

/** A prompt string: written out, or resolved at load time from a `{"$fixture", "$path"}` reference. */
@Serializable(with = PromptTextSerializer::class)
@JvmInline
value class PromptText(val text: String)

object PromptTextSerializer : KSerializer<PromptText> {
    override val descriptor: SerialDescriptor = JsonElement.serializer().descriptor

    override fun deserialize(decoder: Decoder): PromptText {
        val element = (decoder as JsonDecoder).decodeJsonElement()
        return PromptText(
            when {
                element is JsonPrimitive && element.isString -> element.content
                element is JsonObject -> FixtureReference.fromJson(element).resolve()
                else -> throw ScenarioFormatError("a prompt is a string or a \$fixture reference: $element")
            },
        )
    }

    override fun serialize(encoder: Encoder, value: PromptText) =
        throw UnsupportedOperationException("scenarios are read-only")
}

internal fun JsonObject.stringOrNull(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull
