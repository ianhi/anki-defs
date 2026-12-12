package com.ianhuntisaak.defs

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.webkit.WebView
import com.ianhuntisaak.defs.core.server.redactSecrets
import com.ianhuntisaak.defs.core.settings.SecretField
import com.ianhuntisaak.defs.core.settings.SecretStore
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The text the user shares when something goes wrong: the app and phone versions, the
 * [DiagnosticLog], and this app's recent Android log (Android shows an app only its own lines,
 * including the WebView's console). Every secret the app holds is removed by value, and
 * `redactSecrets` removes keys in URLs and headers; nothing is sent anywhere until the user picks
 * where in the share sheet.
 */
object DebugReport {
    private const val LOG_LINES = 600
    private const val MAX_CHARS = 200_000

    /** Blocks on `logcat`: call it off the main thread. */
    fun build(context: Context, diagnostics: DiagnosticLog, secrets: SecretStore): String {
        val text = buildString {
            appendLine("Defs debug report")
            appendLine("App: ${BuildConfig.APPLICATION_ID} ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})")
            appendLine("Android: ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT}), ${Build.MANUFACTURER} ${Build.MODEL}")
            appendLine("WebView: ${WebView.getCurrentWebViewPackage()?.versionName ?: "unknown"}")
            appendLine("AnkiDroid: ${ankiDroidVersion(context)}, access ${if (AnkiDroidContract.hasPermission(context)) "allowed" else "not allowed"}")
            appendLine()
            appendLine("== Problems the app recorded (oldest first) ==")
            appendLine(diagnostics.read().ifBlank { "(none)" })
            appendLine("== Recent Android log ==")
            appendLine(recentLog())
        }
        return redact(text, secrets).takeLast(MAX_CHARS)
    }

    private fun ankiDroidVersion(context: Context): String = try {
        context.packageManager.getPackageInfo(AnkiDroidContract.PACKAGE, 0).versionName ?: "installed"
    } catch (_: PackageManager.NameNotFoundException) {
        "not installed"
    }

    private fun recentLog(): String = try {
        val process = ProcessBuilder("logcat", "-d", "-t", LOG_LINES.toString(), "-v", "threadtime").redirectErrorStream(true).start()
        val output = process.inputStream.bufferedReader().use { it.readText() }
        process.waitFor(5, TimeUnit.SECONDS)
        output.ifBlank { "(empty)" }
    } catch (e: IOException) {
        "(the Android log could not be read: ${e.message})"
    }

    private fun redact(text: String, secrets: SecretStore): String {
        val known = SecretField.entries.mapNotNull { secrets.read(it) }.filter { it.length >= MIN_SECRET_CHARS }
        val byValue = known.fold(text) { acc, secret -> acc.replace(secret, "<redacted>") }
        return redactSecrets(OPENROUTER_KEY.replace(byValue, "<redacted>"))
    }

    private const val MIN_SECRET_CHARS = 8
    private val OPENROUTER_KEY = Regex("sk-or-[A-Za-z0-9_-]+")
}
