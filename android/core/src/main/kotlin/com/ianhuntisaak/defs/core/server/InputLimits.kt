package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError
import java.util.Locale

/**
 * The 400 refusal for an input over its limit, before any AI call. Matches `_limits.too_large`;
 * [size] and [limit] are in [unit].
 */
fun tooLarge(what: String, size: Int, limit: Int, unit: String = "characters"): ClientError =
    ClientError(400, tooLargeMessage(what, size, limit, unit))

/** The message of [tooLarge], for a route that reports it another way (an SSE `error` event). */
fun tooLargeMessage(what: String, size: Int, limit: Int, unit: String = "characters"): String =
    "$what is too large (${"%,d".format(Locale.US, size)} $unit; the limit is ${"%,d".format(Locale.US, limit)})"
