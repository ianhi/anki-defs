package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cost.CallSpec
import com.ianhuntisaak.defs.core.cost.Capability
import com.ianhuntisaak.defs.core.cost.Completion
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.Plan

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
class Ai(private val gateway: Gateway) {
    /** A completion in JSON mode, for replies the caller parses. */
    suspend fun jsonCompletion(
        system: String,
        user: String,
        maxOutputTokens: Int = DEFAULT_JSON_MAX_TOKENS,
        plan: Plan? = null,
        model: String? = null,
    ): Completion = gateway.call(CallSpec(Capability.Json, system, user, maxOutputTokens, model = model), plan)

    /** A plain-text completion. */
    suspend fun textCompletion(
        system: String,
        user: String,
        plan: Plan? = null,
        model: String? = null,
    ): Completion = gateway.call(CallSpec(Capability.Text, system, user, model = model), plan)

    private companion object {
        const val DEFAULT_JSON_MAX_TOKENS = 4096
    }
}
