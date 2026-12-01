package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.shared.DefaultModelKind
import com.ianhuntisaak.defs.core.shared.ModelCapability

/** What a paid completion needs from its model; decides which setting picks the model and what the registry must confirm. */
enum class Capability(val required: List<ModelCapability>) {
    Text(emptyList()),
    Json(listOf(ModelCapability.Json)),
    VisionText(listOf(ModelCapability.Vision)),
    VisionJson(listOf(ModelCapability.Vision, ModelCapability.Json));

    val isVision: Boolean get() = ModelCapability.Vision in required
    val isJson: Boolean get() = ModelCapability.Json in required

    /** Vision calls use their own model setting, so photo routes work without switching the text model. */
    val modelKind: DefaultModelKind get() = if (isVision) DefaultModelKind.Vision else DefaultModelKind.Text
}

/** One image sent with a vision call. */
class ImageInput(val base64: String, val mimeType: String) {
    // Not a data class: the payload is large and must never end up in a log line.
    override fun toString() = "ImageInput($mimeType, ${base64.length} chars)"
}

/**
 * One provider request. [model] overrides the model setting for this call only and must be a
 * registry model; [maxTokens] defaults by capability and is capped at the model's limit.
 * A vision call carries exactly one [image], any other call none. Matches `gateway.CallSpec`.
 */
class CallSpec(
    val capability: Capability,
    val system: String,
    val user: String,
    val maxTokens: Int? = null,
    val image: ImageInput? = null,
    val model: String? = null,
) {
    init {
        require(capability.isVision == (image != null)) { "a vision call needs exactly one image, any other call none" }
    }
}

/** The reply of a metered call; its [usage] is already recorded. Matches `gateway.CallResult`. */
data class Completion(val text: String, val usage: Usage)
