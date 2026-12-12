package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.text.trimSpace
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpMethod
import io.ktor.http.HttpStatusCode
import io.ktor.http.URLDecodeException
import io.ktor.http.decodeURLPart
import io.ktor.server.application.createApplicationPlugin
import io.ktor.server.request.header
import io.ktor.server.request.httpMethod
import io.ktor.server.request.path
import io.ktor.server.response.respond
import java.security.MessageDigest


/** The request headers the guard decides on; an absent header is the empty string. */
class GuardedRequest(
    val host: String,
    val origin: String,
    val secFetchSite: String,
    val authorization: String,
    /** The value of the [ApiToken.COOKIE_NAME] cookie, if sent. */
    val cookieToken: String?,
)

/**
 * The request policy for a request under `/api`. Unlike the desktop servers, loopback is not trusted
 * here (every app on the phone can reach `127.0.0.1`), so the token is always required.
 * Checks in Python's order: Host, Origin, `Sec-Fetch-Site`, then the token. Matches
 * `request_guard.check_request` with `enforce_token` on for every peer.
 *
 * Immutable, so safe to share between threads.
 */
class RequestGuard(token: ApiToken) {
    private val expected = token.value.toByteArray()

    /** `null` to allow the request, else the refusal ([ClientError] has the status and message the client sees). */
    fun check(request: GuardedRequest): ClientError? {
        checkPreflight(request.host, request.origin)?.let { return it }
        if (request.secFetchSite.trimSpace().lowercase() == "cross-site") {
            return ClientError(403, "Forbidden: cross-site request")
        }
        val presented = bearerToken(request.authorization) ?: request.cookieToken
        // MessageDigest.isEqual does not stop at the first differing byte.
        val valid = presented != null && MessageDigest.isEqual(presented.toByteArray(), expected)
        return if (valid) null else ClientError(401, "Invalid or missing API token")
    }
}

/** The token of an `Authorization: Bearer <token>` header (any case of the scheme), or null. */
private fun bearerToken(authorization: String): String? {
    val (scheme, token) = authorization.split(" ", limit = 2).takeIf { it.size == 2 } ?: return null
    return token.takeIf { scheme.equals("bearer", ignoreCase = true) }
}

/** Host and Origin checks only: a preflight carries no credentials. Matches `request_guard.check_preflight`. */
internal fun checkPreflight(host: String, origin: String): ClientError? = when {
    !isHostAllowed(hostFromHeader(host)) -> ClientError(403, "Forbidden: host not allowed")
    origin.isNotEmpty() && !isOriginAllowed(origin) -> ClientError(403, "Forbidden: origin not allowed")
    else -> null
}

private val LOOPBACK_NAMES = setOf("localhost", "127.0.0.1", "::1")

/**
 * Only the loopback names are served. The Python guard also allows Tailscale addresses, the
 * machine's own names and `*.ts.net`; none of that applies on a phone.
 */
internal fun isHostAllowed(hostname: String): Boolean = hostname in LOOPBACK_NAMES

internal fun isOriginAllowed(origin: String): Boolean = isHostAllowed(originHostname(origin))

/**
 * The hostname of a Host header value: trimmed, lowercased, port stripped, `[v6]` unwrapped,
 * trailing dots removed. Matches `request_guard.host_from_header`.
 */
internal fun hostFromHeader(header: String): String {
    val value = header.trimSpace().lowercase()
    if (value.startsWith("[")) {
        val end = value.indexOf(']')
        return if (end == -1) "" else value.substring(1, end)
    }
    val withoutPort = if (value.count { it == ':' } == 1) value.substringBefore(':') else value
    return withoutPort.trimEnd('.')
}

/**
 * The hostname of an Origin header, or `""` for `null`, an unparseable origin or one without an
 * authority. Matches `request_guard.origin_hostname`.
 */
internal fun originHostname(origin: String): String {
    val trimmed = origin.trimSpace()
    if (trimmed.lowercase() == "null") return ""
    val authority = authorityOf(trimmed) ?: return ""
    // An unbalanced bracket is an invalid URL.
    if (('[' in authority) != (']' in authority)) return ""
    val hostInfo = authority.substringAfterLast('@')
    val host = if ('[' in hostInfo) hostInfo.substringAfter('[').substringBefore(']') else hostInfo.substringBefore(':')
    return host.lowercase().trimEnd('.')
}

private val SCHEME = Regex("^[A-Za-z][A-Za-z0-9+.-]*:")

/** The `//authority` part of [url], with or without a scheme, or null when there is none. */
private fun authorityOf(url: String): String? {
    val rest = SCHEME.find(url)?.let { url.substring(it.range.last + 1) } ?: url
    return rest.takeIf { it.startsWith("//") }?.drop(2)?.takeWhile { it !in "/?#" }
}

/** CORS response headers: the Origin is echoed only when allowed, never `*`. Matches `request_guard.cors_headers`. */
internal fun corsHeaders(origin: String): Map<String, String> =
    if (origin.isNotEmpty() && isOriginAllowed(origin)) {
        mapOf("Vary" to "Origin", "Access-Control-Allow-Origin" to origin)
    } else {
        mapOf("Vary" to "Origin")
    }

private val PREFLIGHT_HEADERS = mapOf(
    "Access-Control-Allow-Methods" to "GET, POST, PUT, DELETE, OPTIONS",
    "Access-Control-Allow-Headers" to "Content-Type, Authorization",
    "Access-Control-Max-Age" to "86400",
)

/**
 * Whether the router could send [path] to an `/api` route. The router skips empty segments and
 * decodes each one, so `//api/x` and `/%61pi/x` reach `/api/x`: the first nonempty segment,
 * decoded, decides. One that does not decode, or a dot segment, is guarded too (fails closed).
 */
private fun isApiPath(path: String): Boolean {
    val first = path.split('/').firstOrNull { it.isNotEmpty() } ?: return false
    val decoded = try {
        first.decodeURLPart()
    } catch (_: URLDecodeException) {
        return true
    }
    return decoded == "api" || decoded == "." || decoded == ".."
}

/**
 * Guards every request under `/api` with [RequestGuard] (a refusal is a [ClientError], so it answers
 * as JSON like every other error), answers preflights, and adds CORS headers to every response.
 * Static files and the SPA need no token, so the page can load. Matches the hooks of
 * `web_app._install_guard`.
 */
internal fun requestGuardPlugin(token: ApiToken) = createApplicationPlugin("RequestGuard") {
    val guard = RequestGuard(token)

    onCall { call ->
        val request = call.request
        val host = request.header(HttpHeaders.Host).orEmpty()
        val origin = request.header(HttpHeaders.Origin).orEmpty()
        val api = isApiPath(request.path())
        if (request.httpMethod == HttpMethod.Options) {
            if (api) checkPreflight(host, origin)?.let { throw it }
            PREFLIGHT_HEADERS.forEach { (name, value) -> call.response.headers.append(name, value) }
            call.respond(HttpStatusCode.OK)
        } else if (api) {
            val guarded = GuardedRequest(
                host = host,
                origin = origin,
                secFetchSite = request.header("Sec-Fetch-Site").orEmpty(),
                authorization = request.header(HttpHeaders.Authorization).orEmpty(),
                cookieToken = request.cookies[ApiToken.COOKIE_NAME],
            )
            guard.check(guarded)?.let { throw it }
        }
    }

    onCallRespond { call, _ ->
        corsHeaders(call.request.header(HttpHeaders.Origin).orEmpty())
            .forEach { (name, value) -> call.response.headers.append(name, value) }
    }
}
