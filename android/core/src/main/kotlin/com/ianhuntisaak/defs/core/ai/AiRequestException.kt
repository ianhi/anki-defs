package com.ianhuntisaak.defs.core.ai

import java.io.IOException

/**
 * A provider request failed. Routes turn it into a user message (the counterpart of catching
 * `httpx.HTTPError`); nothing retries it. Not a `RuntimeException`, like `httpx.HTTPError`.
 */
sealed class AiRequestException(message: String, cause: Throwable? = null) : Exception(message, cause) {
    /** The provider answered with an error status; [detail] is its own message. */
    class Rejected(val status: Int, val detail: String) : AiRequestException("AI provider returned HTTP $status")

    /** The request never got an answer (no connection, timeout, dropped connection). */
    class Unreachable(cause: IOException) : AiRequestException("Network error talking to the AI provider: ${cause.message}", cause)
}
