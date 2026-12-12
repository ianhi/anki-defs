package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.CircuitNotice
import com.ianhuntisaak.defs.core.server.routes.ankiRoutes
import com.ianhuntisaak.defs.core.server.routes.comprehensibilityRoutes
import com.ianhuntisaak.defs.core.server.routes.chatRoutes
import com.ianhuntisaak.defs.core.server.routes.commonRoutes
import com.ianhuntisaak.defs.core.server.routes.nameRoutes
import com.ianhuntisaak.defs.core.server.routes.pdfRoutes
import com.ianhuntisaak.defs.core.server.routes.photoRoutes
import com.ianhuntisaak.defs.core.server.routes.promptRoutes
import com.ianhuntisaak.defs.core.server.routes.sessionRoutes
import com.ianhuntisaak.defs.core.server.routes.settingsRoutes
import com.ianhuntisaak.defs.core.server.routes.textRoutes
import com.ianhuntisaak.defs.core.server.routes.storyRoutes
import com.ianhuntisaak.defs.core.server.routes.translateRoutes
import com.ianhuntisaak.defs.core.server.routes.ttsRoutes
import com.ianhuntisaak.defs.core.server.routes.usageRoutes
import com.ianhuntisaak.defs.core.shared.AssetSource
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.defaultForFilePath
import io.ktor.server.application.Application
import io.ktor.server.application.install
import io.ktor.server.plugins.statuspages.StatusPages
import io.ktor.server.response.header
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.routing
import kotlinx.serialization.Serializable

/** Everything the server needs from its host. */
class ServerDeps(
    /** What `/api/platform` reports. */
    val platform: String,
    /** Bundled files; the built client is under `web/`. */
    val assets: AssetSource,
    /** Every backend service; routes take what they need from it. */
    val backend: Backend,
    /** What every request under `/api` must present. */
    val apiToken: ApiToken,
    /** The lifetime of every event stream, for the host's process keep-alive. */
    val jobTracker: JobTracker,
    /** Hears about requests that failed on the server (the host's diagnostics). */
    val failures: FailureListener = FailureListener { _, _ -> },
)

/**
 * The one app builder (matches `web_app.build_app`): errors, every route module, the SPA last.
 * The Android host and every test call it; nothing else installs routes or plugins.
 */
fun buildServer(deps: ServerDeps): Application.() -> Unit = {
    attributes.put(JobTrackerKey, deps.jobTracker)
    install(failureReportingPlugin(deps.failures))
    installErrors()
    install(requestGuardPlugin(deps.apiToken))
    routing {
        commonRoutes(deps.platform)
        ankiRoutes(deps.backend)
        comprehensibilityRoutes(deps.backend)
        settingsRoutes(deps.backend)
        sessionRoutes(deps.backend.sessionCards, deps.backend.usageLog, deps.backend.shared.limits.session)
        usageRoutes(deps.backend)
        chatRoutes(deps.backend)
        textRoutes(deps.backend)
        nameRoutes(deps.backend)
        promptRoutes(deps.backend)
        translateRoutes(deps.backend)
        storyRoutes(deps.backend)
        ttsRoutes(deps.backend)
        pdfRoutes(deps.backend)
        photoRoutes(deps.backend)
        spa(deps.assets)
    }
}

private fun Application.installErrors() {
    install(StatusPages) {
        // The other report of a breaker trip is the stream's (`Sse.kt`): plain routes answer 429.
        exception<AiCircuitTripped> { call, e -> call.respondJson(BreakerRefusal(e.notice.message, e.notice), HttpStatusCode.TooManyRequests) }
        exception<ClientError> { call, e -> call.respondError(HttpStatusCode.fromValue(e.status), e.message) }
        // Matches the `sqlite3.Error` branch of the plugin in `routes/common.py`.
        exception<StorageError> { call, _ -> call.respondError(HttpStatusCode.InternalServerError, "Storage error") }
        status(HttpStatusCode.NotFound) { call, _ -> call.respondError(HttpStatusCode.NotFound, "Not Found") }
    }
}

/** The 429 body of a tripped breaker: the message and the full notice. Matches the breaker plugin of `routes/common.py`. */
@Serializable
private class BreakerRefusal(val error: String, val notice: CircuitNotice)

/** A file of the built client and the path it was found under. */
private class WebFile(val path: String, val bytes: ByteArray)

/**
 * The file for [path] under `web/`; an extensionless path that matches no file is a client-side
 * route and gets `index.html`.
 */
private fun AssetSource.webFile(path: String): WebFile? {
    read("web/$path")?.let { return WebFile(path, it) }
    if ('.' in path.substringAfterLast('/')) return null
    return read("web/index.html")?.let { WebFile("index.html", it) }
}

/** Static files from `web/`, `index.html` for app paths; matches `web_app._install_spa`. */
private fun Route.spa(assets: AssetSource) {
    get("/{path...}") {
        val path = call.parameters.getAll("path").orEmpty().joinToString("/").ifEmpty { "index.html" }
        val file = if (path == "api" || path.startsWith("api/")) null else assets.webFile(path)
        if (file == null) {
            call.respondError(HttpStatusCode.NotFound, "Not Found")
            return@get
        }
        // Vite's content-hashed bundles never change; everything else is revalidated.
        val immutable = "assets/" in file.path
        call.response.header("Cache-Control", if (immutable) "public, max-age=31536000, immutable" else "no-cache")
        call.respondBytes(file.bytes, ContentType.defaultForFilePath(file.path))
    }
}
