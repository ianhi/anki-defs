package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import io.ktor.server.application.createApplicationPlugin
import io.ktor.server.application.hooks.CallFailed
import io.ktor.server.request.httpMethod
import io.ktor.server.request.path

/** Hears about a request that failed on the server: its method and path, and the cause. */
fun interface FailureListener {
    fun onFailure(request: String, cause: Throwable)
}

/**
 * Reports every request that ends in an exception the app did not expect to [listener], for the
 * host's diagnostics. It only observes: the failure still reaches StatusPages (or Ktor's 500) as
 * before. A refusal the client is meant to see ([ClientError], a breaker trip) is not a failure.
 */
internal fun failureReportingPlugin(listener: FailureListener) = createApplicationPlugin("FailureReporting") {
    on(CallFailed) { call, cause ->
        if (cause !is ClientError && cause !is AiCircuitTripped) {
            listener.onFailure("${call.request.httpMethod.value} ${call.request.path()}", cause)
        }
    }
}
