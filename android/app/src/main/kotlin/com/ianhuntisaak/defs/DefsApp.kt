package com.ianhuntisaak.defs

import android.app.Application
import android.util.Log
import androidx.sqlite.SQLiteException
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.Platform
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.shared.SharedDataException
import com.ianhuntisaak.defs.core.server.buildServer
import io.ktor.server.cio.CIO
import io.ktor.server.engine.EmbeddedServer
import io.ktor.server.engine.embeddedServer
import java.io.IOException
import kotlinx.coroutines.runBlocking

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
    private var backend: Backend? = null

    override fun onCreate() {
        super.onCreate()
        // Binding is network I/O: keep it off the main thread.
        Thread(::startServer, "defs-server-start").start()
    }

    private fun startServer() {
        val assets = AndroidAssetSource(assets)
        val platform = Platform(
            assets = assets,
            dataDir = filesDir.toPath().resolve(DATA_DIR),
            secrets = KeystoreSecretStore(this),
            anki = AnkiDroidTransport(this),
        )
        val services = try {
            runBlocking { Backend.open(platform) }
        } catch (e: SharedDataException) {
            fail("The app's bundled data is broken (${e.message}). Reinstall Defs.")
            return
        } catch (e: SQLiteException) {
            fail("The app's database could not be opened (${e.message}).")
            return
        }
        backend = services
        val deps = ServerDeps(platform = PLATFORM, assets = assets, anki = services.anki)
        try {
            server = embeddedServer(CIO, host = HOST, port = PORT, module = buildServer(deps)).start(wait = false)
            serverState = ServerState.Running
            Log.i(TAG, "Server listening on $HOST:$PORT")
        } catch (e: IOException) {
            // A fixed port, never a fallback: the client's localStorage is keyed by origin.
            fail("Port $PORT is in use (${e.message}). Close the other app using it and reopen Defs.")
        }
    }

    private fun fail(message: String) {
        serverState = ServerState.Failed(message)
        Log.e(TAG, "Server failed to start: $message")
    }

    companion object {
        const val HOST = "127.0.0.1"
        const val PORT = 28737
        const val PLATFORM = "android"
        const val TAG = "AnkiDefs"
        const val ORIGIN = "http://$HOST:$PORT"

        /** Under `filesDir`: `settings.json` and `session.db`. */
        const val DATA_DIR = "anki-defs"
    }
}
