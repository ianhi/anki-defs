package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.text.longOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement

/** The 409 body of a bulk job that needs the user's confirmation first. */
@Serializable
class ConfirmationRequired(val error: String, val estimatedCalls: Int)

/**
 * The server's half of estimate-and-confirm for a bulk paid job; matches `_helpers.require_confirmation`.
 * Null when the job may start: it needs at most [confirmAbove] calls, or [confirmedCalls] (the
 * request's own `confirmedCalls`, a JSON integer) covers this server's own [estimatedCalls] for the
 * same input. Otherwise the 409 body to answer with. Makes no AI call.
 */
fun requireConfirmation(confirmedCalls: JsonElement?, estimatedCalls: Int, confirmAbove: Int): ConfirmationRequired? {
    if (estimatedCalls <= confirmAbove) return null
    if ((confirmedCalls.longOrNull() ?: Long.MIN_VALUE) >= estimatedCalls) return null
    return ConfirmationRequired(
        "This job will make about $estimatedCalls AI calls and needs confirmation before it starts.",
        estimatedCalls,
    )
}
