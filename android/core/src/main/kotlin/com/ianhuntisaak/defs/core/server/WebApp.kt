package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.server.routes.ankiRoutes
import com.ianhuntisaak.defs.core.server.routes.commonRoutes
import com.ianhuntisaak.defs.core.shared.AssetSource
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.defaultForFilePath
import io.ktor.server.application.Application
import io.ktor.server.application.install
import io.ktor.server.plugins.statuspages.StatusPages
import io.ktor.server.response.header
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.get
import io.ktor.server.routing.routing

/** Everything the server needs from its host. */
class ServerDeps(
    /** What `/api/platform` reports. */
    val platform: String,
    /** Bundled files; the built client is under `web/`. */
    val assets: AssetSource,
    /** The Anki backend over the platform's transport. */
    val anki: AnkiEngine,
)

/**
 * The one app builder (port of `web_app.build_app`): errors, every route module, the SPA last.
 * The Android host and every test call it; nothing else installs routes or plugins.
 */
fun buildServer(deps: ServerDeps): Application.() -> Unit = {
    installErrors()
    routing {
        commonRoutes(deps.platform)
        ankiRoutes(deps.anki)
        spa(deps.assets)
    }
}

private fun Application.installErrors() {
    install(StatusPages) {
        exception<ClientError> { call, e -> call.respondError(HttpStatusCode.fromValue(e.status), e.message) }
        status(HttpStatusCode.NotFound) { call, _ -> call.respondError(HttpStatusCode.NotFound, "Not Found") }
    }
}

/** Port of `web_app._install_spa`: static files from `web/`, `index.html` for app paths. */
private fun io.ktor.server.routing.Route.spa(assets: AssetSource) {
    get("/{path...}") {
        val path = call.parameters.getAll("path").orEmpty().joinToString("/").ifEmpty { "index.html" }
        if (path == "api" || path.startsWith("api/")) {
            call.respondError(HttpStatusCode.NotFound, "Not Found")
            return@get
        }
        var served = path
        var bytes = assets.read("web/$path")
        if (bytes == null && !path.substringAfterLast('/').contains('.')) {
            served = "index.html"
            bytes = assets.read("web/index.html")
        }
        if (bytes == null) {
            call.respondError(HttpStatusCode.NotFound, "Not Found")
            return@get
        }
        // Vite's content-hashed bundles never change; everything else is revalidated.
        val immutable = "assets/" in served
        call.response.header("Cache-Control", if (immutable) "public, max-age=31536000, immutable" else "no-cache")
        call.respondBytes(bytes, ContentType.defaultForFilePath(served))
    }
}
