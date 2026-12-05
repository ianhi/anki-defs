package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.text.codePointLength

private const val MAX_DETAIL_CODE_POINTS = 500

/**
 * What to tell the user about a failed provider request: the status with a hint what to do, and
 * the provider's own message. Matches `_utils.format_http_error`.
 */
fun AiRequestException.userMessage(): String = when (this) {
    is AiRequestException.Rejected -> "AI provider returned HTTP $status${hint(status)}\n\n${detail.truncated()}"
    is AiRequestException.Unreachable -> message.orEmpty()
}

private fun hint(status: Int): String = when (status) {
    401, 403 -> " — check your API key in Settings."
    429 -> " — rate limited; wait a moment or check your plan."
    400 -> " — the request was rejected (bad model name or invalid API key)."
    else -> ""
}

private fun String.truncated(): String =
    if (codePointLength() <= MAX_DETAIL_CODE_POINTS) this else substring(0, offsetByCodePoints(0, MAX_DETAIL_CODE_POINTS)) + "…"
