package com.ianhuntisaak.defs.core

/**
 * An error answer decided anywhere below a route (parsing, a store refusing, Anki unreachable).
 * Matches `http_errors.ClientError`: throw it instead of returning an error body; the app-wide handler
 * in `buildServer` turns it into `{"error": message}` with its status. Open so a refusal with its
 * own meaning (a model lacking a capability) can be told apart by type.
 */
open class ClientError(val status: Int, override val message: String) : Exception(message)
