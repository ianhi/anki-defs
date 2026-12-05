package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cost.CallSpec
import com.ianhuntisaak.defs.core.cost.Capability
import com.ianhuntisaak.defs.core.cost.Completion
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.shared.AiLimits

/**
 * The paid AI calls the features make, each one metered completion through the [Gateway]. Prompts
 * come from the prompt builders and replies are parsed by the caller; this only sends. The usage of
 * every call is already recorded when it returns. Matches `ai.get_json_completion` and
 * `ai.get_text_completion`.
 *
 * Every call runs in the caller's coroutine (its cancellation is the gateway's cancel check) and
 * never retries. A reply whose JSON is malformed is healed by the caller with one more
 * [jsonCompletion] that passes the same [Plan]; nothing here repeats a call.
 *
 * [model] overrides the model setting for one call (registry models only).
 */
class Ai(private val gateway: Gateway, private val limits: AiLimits) {
    /** A completion in JSON mode, for replies the caller parses. */
    suspend fun jsonCompletion(
        system: String,
        user: String,
        maxOutputTokens: Int = limits.defaultTextMaxTokens,
        plan: Plan? = null,
        model: String? = null,
    ): Completion = gateway.call(CallSpec(Capability.Json, system, user, maxOutputTokens, model = model), plan)

    /** A vision completion that reads [image]; its reply is JSON when [json] is set, else text. */
    suspend fun visionCompletion(
        system: String,
        user: String,
        image: ImageInput,
        json: Boolean,
        plan: Plan? = null,
    ): Completion =
        gateway.call(CallSpec(if (json) Capability.VisionJson else Capability.VisionText, system, user, image = image), plan)

    /** A plain-text completion. */
    suspend fun textCompletion(
        system: String,
        user: String,
        plan: Plan? = null,
        model: String? = null,
    ): Completion = gateway.call(CallSpec(Capability.Text, system, user, model = model), plan)
}
