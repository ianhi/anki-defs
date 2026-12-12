package com.ianhuntisaak.defs

import android.util.Log
import com.ianhuntisaak.defs.core.server.redactSecrets
import java.io.File
import java.io.IOException
import java.time.Instant

/**
 * The app's own record of what went wrong, kept across restarts for the debug report: server
 * request failures, storage errors and crashes. A small text file in app-private storage; when it
 * passes [MAX_BYTES] only its newer half is kept. Every entry is redacted before it is written.
 */
class DiagnosticLog(private val file: File) {
    @Synchronized
    fun record(what: String, cause: Throwable? = null) {
        val entry = buildString {
            append(Instant.now()).append("  ").append(what).append('\n')
            if (cause != null) append(cause.stackTraceToString().lineSequence().take(MAX_TRACE_LINES).joinToString("\n")).append('\n')
        }
        Log.e(DefsApp.TAG, redactSecrets(entry))
        try {
            file.parentFile?.mkdirs()
            file.appendText(redactSecrets(entry) + "\n")
            if (file.length() > MAX_BYTES) {
                val text = file.readText()
                file.writeText(text.substring(text.length - MAX_BYTES / 2).substringAfter('\n'))
            }
        } catch (e: IOException) {
            Log.e(DefsApp.TAG, "Could not write the diagnostics file: ${e.message}")
        }
    }

    /** Every kept entry, oldest first; empty when nothing went wrong. */
    @Synchronized
    fun read(): String = try {
        if (file.exists()) file.readText() else ""
    } catch (e: IOException) {
        "(the diagnostics file could not be read: ${e.message})"
    }

    private companion object {
        const val MAX_BYTES = 128 * 1024
        const val MAX_TRACE_LINES = 40
    }
}
