package com.ianhuntisaak.defs

import android.app.Application
import android.util.Log
import android.database.SQLException
import com.ianhuntisaak.defs.core.db.DriverErrors
import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.Platform
import com.ianhuntisaak.defs.core.server.ActiveJobs
import com.ianhuntisaak.defs.core.server.ApiToken
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.shared.SharedDataException
import com.ianhuntisaak.defs.core.server.buildServer
import io.ktor.server.cio.CIO
import io.ktor.server.engine.EmbeddedServer
import io.ktor.server.engine.embeddedServer
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import kotlinx.coroutines.runBlocking

/** Starts the backend once per process; the WebView talks to it over loopback. */
class DefsApp : Application() {
    sealed interface ServerState {
        data object Starting : ServerState
        /** The server answers; every request under `/api` must present [token]. */
        data class Running(val token: ApiToken) : ServerState
        data class Failed(val message: String) : ServerState
    }

    @Volatile
    var serverState: ServerState = ServerState.Starting
        private set

    private var server: EmbeddedServer<*, *>? = null

    @Volatile
    private var visibleActivity: MainActivity? = null

    @Volatile
    private var activeJobs: ActiveJobs? = null

    /** The longest side a photo is shrunk to before the page sees it (`limits.json` `photo.maxSide`); set at startup. */
    @Volatile
    var photoMaxSide: Int? = null
        private set

    /** What went wrong, kept across restarts for the debug report. */
    val diagnostics: DiagnosticLog by lazy { DiagnosticLog(filesDir.resolve("$DATA_DIR/diagnostics.log")) }

    /** Whether the server has an open stream job (the keep-alive service asks before it stays). */
    fun hasActiveJobs(): Boolean = (activeJobs?.activeCount ?: 0) > 0

    override fun onCreate() {
        super.onCreate()
        recordCrashes()
        // Binding is network I/O: keep it off the main thread.
        Thread(::startServer, "defs-server-start").start()
    }

    fun activityVisible(activity: MainActivity) {
        visibleActivity = activity
    }

    fun activityHidden(activity: MainActivity) {
        if (visibleActivity === activity) visibleActivity = null
    }

    private fun startServer() {
        val assets = AndroidAssetSource(assets)
        val platform = Platform(
            assets = assets,
            dataDir = filesDir.toPath().resolve(DATA_DIR),
            secrets = KeystoreSecretStore(this),
            anki = AnkiDroidTransport(this),
            driverErrors = AndroidDriverErrors,
            onStorageError = { diagnostics.record("A usage row or breaker seed could not be stored", it) },
        )
        val services = try {
            runBlocking { Backend.open(platform) }
        } catch (e: SharedDataException) {
            fail("The app's bundled data is broken (${e.message}). Reinstall Defs.")
            return
        } catch (e: StorageError) {
            fail("The app's database could not be opened (${e.message}).")
            return
        }
        photoMaxSide = services.shared.limits.photo.maxSide
        val token = try {
            ApiToken.loadOrCreate(platform.secrets).also { if (BuildConfig.DEBUG) writeDebugToken(it) }
        } catch (e: GeneralSecurityException) {
            fail("The app's secure storage failed (${e.message}). Close and reopen Defs.")
            return
        } catch (e: IllegalStateException) {
            fail("The app's secure storage could not be written (${e.message}). Close and reopen Defs.")
            return
        } catch (e: IOException) {
            fail("The debug token could not be written (${e.message}).")
            return
        }
        val jobs = ActiveJobs(object : ActiveJobs.Listener {
            override fun onFirstJobStarted() {
                ActiveWorkService.start(this@DefsApp)
                visibleActivity?.requestNotificationPermission()
            }

            override fun onLastJobEnded() {
                ActiveWorkService.stop()
            }
        })
        activeJobs = jobs
        val deps = ServerDeps(
            platform = PLATFORM,
            assets = assets,
            backend = services,
            apiToken = token,
            jobTracker = jobs,
            failures = { request, cause -> diagnostics.record("Request failed: $request", cause) },
        )
        try {
            server = embeddedServer(CIO, host = HOST, port = PORT, module = buildServer(deps)).start(wait = false)
            serverState = ServerState.Running(token)
            Log.i(TAG, "Server listening on $HOST:$PORT")
        } catch (e: IOException) {
            // A fixed port, never a fallback: the client's localStorage is keyed by origin.
            fail("Port $PORT is in use (${e.message}). Close the other app using it and reopen Defs.")
        }
    }

    /** Debug builds only: lets `adb run-as` tests call the API. The file is owner-only, inside app-private storage. */
    @Throws(IOException::class)
    private fun writeDebugToken(token: ApiToken) {
        val file = File(filesDir, "$DATA_DIR/debug-token")
        file.parentFile?.mkdirs()
        file.createNewFile()
        file.setReadable(false, false)
        file.setWritable(false, false)
        file.setReadable(true, true)
        file.setWritable(true, true)
        file.writeText(token.value)
    }

    private fun fail(message: String) {
        serverState = ServerState.Failed(message)
        diagnostics.record("Server failed to start: $message")
    }

    /** A crash is written to [diagnostics] before Android's own handler ends the process. */
    private fun recordCrashes() {
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            diagnostics.record("Crash on thread ${thread.name}", error)
            previous?.uncaughtException(thread, error)
        }
    }

    companion object {
        const val HOST = "127.0.0.1"
        const val PORT = 28737
        const val PLATFORM = "android"
        const val TAG = "AnkiDefs"
        const val SCHEME = "http"
        const val ORIGIN = "$SCHEME://$HOST:$PORT"

        /** Under `filesDir`: `settings.json` and `session.db`. */
        const val DATA_DIR = "anki-defs"
    }
}

/** The bundled SQLite driver raises `android.database.SQLException` on Android (see [DriverErrors]). */
private object AndroidDriverErrors : DriverErrors {
    override fun <T> translate(block: () -> T): T =
        try {
            block()
        } catch (e: SQLException) {
            throw StorageError(e)
        }
}
