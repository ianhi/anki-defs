package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import io.ktor.http.HttpStatusCode

/**
 * The result of a paid call whose failure is reported to the client rather than thrown: the value,
 * or the message of a provider failure or a missing key. A breaker trip is neither; it propagates.
 */
internal sealed interface Attempt<out T> {
    class Ok<T>(val value: T) : Attempt<T>

    class Failed(val message: String, val missingKey: Boolean) : Attempt<Nothing>
}

internal inline fun <T> attempt(call: () -> T): Attempt<T> =
    try {
        Attempt.Ok(call())
    } catch (e: AiRequestException) {
        Attempt.Failed(e.userMessage(), missingKey = false)
    } catch (e: MissingApiKeyError) {
        Attempt.Failed(e.message.orEmpty(), missingKey = true)
    }

/** The status of a missing API key on every plain route (Python's uncaught or `RuntimeError` path). */
internal const val MISSING_KEY_STATUS = 500

/**
 * Runs a paid call for a plain route: a provider failure is a [ClientError] with [failedStatus]
 * and the provider's message; a missing key is a [MISSING_KEY_STATUS] whose text
 * [missingKeyMessage] makes from the key error's message. Matches the per-route `except` blocks of
 * `routes/chat.py` and `routes/anki.py`.
 */
internal inline fun <T> aiCall(
    failedStatus: Int,
    missingKeyMessage: (String) -> String = { it },
    call: () -> T,
): T = when (val result = attempt(call)) {
    is Attempt.Ok -> result.value
    is Attempt.Failed -> when {
        result.missingKey -> throw ClientError(MISSING_KEY_STATUS, missingKeyMessage(result.message))
        else -> throw ClientError(failedStatus, result.message)
    }
}

/**
 * Runs one paid call of a plain route: a provider failure is a [ClientError] with its status and
 * message (a network failure a 500 saying [failure]), a missing key a 500. A breaker trip is neither;
 * it propagates to the 429 handler.
 */
internal inline fun <T> paidCall(failure: String, call: () -> T): T =
    try {
        call()
    } catch (e: AiRequestException.Rejected) {
        throw ClientError(e.status, e.userMessage())
    } catch (e: AiRequestException.Unreachable) {
        throw ClientError(HttpStatusCode.InternalServerError.value, "$failure: ${e.message}")
    } catch (e: MissingApiKeyError) {
        throw ClientError(MISSING_KEY_STATUS, e.message.orEmpty())
    }
