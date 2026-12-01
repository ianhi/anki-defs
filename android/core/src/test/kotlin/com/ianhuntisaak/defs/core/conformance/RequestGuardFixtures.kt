package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.server.checkPreflight
import com.ianhuntisaak.defs.core.server.hostFromHeader
import com.ianhuntisaak.defs.core.server.originHostname
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * Fixture adapters for the `request_guard.*` functions that hold on a phone. The rest stay pending
 * because their cases need Tailscale (`is_tailscale_ip`, `is_host_allowed`, `is_origin_allowed`,
 * `cors_headers`), trust a loopback or Tailscale peer without a token (`check_request`), or
 * concern `X-Forwarded-For`, which the Android server has no proxy for (`effective_peer`,
 * `is_loopback_ip`).
 */
object RequestGuardFixtures {
    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf(
        "request_guard.host_from_header" to { i -> JsonPrimitive(hostFromHeader(i.field("host"))) },
        "request_guard.origin_hostname" to { i -> JsonPrimitive(originHostname(i.field("origin"))) },
        "request_guard.check_preflight" to { i ->
            checkPreflight(i.field("host"), i.field("origin"))?.let {
                buildJsonObject {
                    put("status", JsonPrimitive(it.status))
                    put("message", JsonPrimitive(it.message))
                }
            } ?: JsonNull
        },
    )

    private fun JsonElement.field(name: String) = jsonObject.getValue(name).jsonPrimitive.content
}
