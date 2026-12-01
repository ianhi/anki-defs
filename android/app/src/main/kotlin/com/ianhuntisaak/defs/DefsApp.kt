package com.ianhuntisaak.defs

import android.app.Application
import android.util.Log
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.server.buildServer
import io.ktor.server.cio.CIO
import io.ktor.server.engine.EmbeddedServer
import io.ktor.server.engine.embeddedServer
import java.io.IOException

/** Starts the backend once per process; the WebView talks to it over loopback. */
class DefsApp : Application() {
    sealed interface ServerState {
        data object Starting : ServerState
        data object Running : ServerState
        data class Failed(val message: String) : ServerState
    }

    @Volatile
    var serverState: ServerState = ServerState.Starting
        private set

    private var server: EmbeddedServer<*, *>? = null

    override fun onCreate() {
        super.onCreate()
        // Binding is network I/O: keep it off the main thread.
        Thread(::startServer, "defs-server-start").start()
    }

    private fun startServer() {
        val deps = ServerDeps(
            platform = PLATFORM,
            assets = AndroidAssetSource(assets),
            anki = AnkiEngine(AnkiDroidTransport(this)),
        )
        try {
            server = embeddedServer(CIO, host = HOST, port = PORT, module = buildServer(deps)).start(wait = false)
            serverState = ServerState.Running
            Log.i(TAG, "Server listening on $HOST:$PORT")
        } catch (e: IOException) {
            // A fixed port, never a fallback: the client's localStorage is keyed by origin.
            serverState = ServerState.Failed("Port $PORT is in use (${e.message}). Close the other app using it and reopen Defs.")
            Log.e(TAG, "Server failed to start: ${e.message}")
        }
    }

    companion object {
        const val HOST = "127.0.0.1"
        const val PORT = 28737
        const val PLATFORM = "android"
        const val TAG = "AnkiDefs"
        const val ORIGIN = "http://$HOST:$PORT"
    }
}
