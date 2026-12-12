package com.ianhuntisaak.defs

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Log
import android.view.WindowInsetsController
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import java.io.File

/**
 * The app's main window: the client at `/` (Chat), with the file chooser and camera, the
 * microphone for recordings, AnkiDroid's permission and the notification prompt. Back goes up
 * one level in the client; at the root it backgrounds the app (never `finish()`: leaving must
 * not drop paid work).
 */
class MainActivity : WebHostActivity() {
    private var visible = false

    /** The page's microphone request while Android's own permission dialog is open. */
    private var pendingAudio: PermissionRequest? = null

    /** The page's file chooser while the system picker or camera is open: answered exactly once. */
    private var pendingChooser: ValueCallback<Array<Uri>>? = null

    /** The cache file the camera is writing to; set only with [pendingChooser]. */
    private var cameraFile: File? = null

    /** Whether AnkiDroid access was granted when the page last loaded; a grant made in Android's settings reloads it. */
    private var ankiGrantedAtLoad = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState) // shows "Starting…" and waits for the server
        Log.i(DefsApp.TAG, "Defs started")
        matchBarIconsToTheme() // needs the decor view that setContentView creates
        requestAnkiPermission()
    }

    override fun pageUrl(): String = "${DefsApp.ORIGIN}/"

    override fun onClientShown(view: WebView) {
        ankiGrantedAtLoad = AnkiDroidContract.hasPermission(this)
    }

    // Leaving must not drop paid work: at the root Back backgrounds the app, never `finish()`.
    override fun onBackAtRoot() {
        moveTaskToBack(true)
    }

    override fun newChromeClient(): WebChromeClient = MainChromeClient()

    override fun onStart() {
        super.onStart()
        visible = true
        (application as DefsApp).activityVisible(this)
        // Back from Android's settings with AnkiDroid newly allowed: the page loads its decks again.
        val view = webView
        if (view != null && !ankiGrantedAtLoad && AnkiDroidContract.hasPermission(this)) {
            ankiGrantedAtLoad = true
            view.reload()
        }
    }

    override fun onStop() {
        visible = false
        (application as DefsApp).activityHidden(this)
        super.onStop()
    }

    override fun onDestroy() {
        pendingAudio?.deny()
        pendingAudio = null
        finishChooser(null)
        super.onDestroy()
    }

    /** Asks on the first visible job, once per install; the service also runs when permission is denied. */
    fun requestNotificationPermission() {
        main.post {
            if (!visible || isFinishing || isDestroyed || Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return@post
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return@post
            val preferences = getPreferences(MODE_PRIVATE)
            if (preferences.getBoolean(NOTIFICATION_PERMISSION_ASKED, false)) return@post
            preferences.edit().putBoolean(NOTIFICATION_PERMISSION_ASKED, true).apply()
            // POST_NOTIFICATIONS controls the drawer notification, not the foreground service itself.
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), NOTIFICATION_PERMISSION_REQUEST)
        }
    }

    /**
     * Asks once per launch for AnkiDroid's database permission when AnkiDroid is installed and
     * it is not yet granted. The client learns the result from `/api/anki/status`.
     */
    private fun requestAnkiPermission() {
        if (AnkiDroidContract.isInstalled(this) && !AnkiDroidContract.hasPermission(this)) requestPermissions(arrayOf(AnkiDroidContract.READ_WRITE_PERMISSION), ANKI_PERMISSION_REQUEST)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == ANKI_PERMISSION_REQUEST) {
            // The page may already have asked for the decks and been refused; it asks again on a
            // reload. The prompt comes at startup, before anything can be typed into the page.
            if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) {
                ankiGrantedAtLoad = true
                webView?.reload()
            }
            return
        }
        if (requestCode != AUDIO_PERMISSION_REQUEST) return
        val request = pendingAudio ?: return
        pendingAudio = null
        if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) request.grant(AUDIO_ONLY) else request.deny()
    }

    /** Dark status and navigation bar icons on the light theme, light ones on the dark (night) theme. */
    private fun matchBarIconsToTheme() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
            val light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(if (night) 0 else light, light)
        }
    }

    // The manifest keeps the Activity (and its WebView, with any running work) across a dark mode
    // change; the bars follow at once, the page's "System" theme at the next start.
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        matchBarIconsToTheme()
    }

    /**
     * Grants the microphone, and nothing else, to our own origin for the Reader's recordings,
     * asking Android for `RECORD_AUDIO` the first time. A refusal reaches the page as a failed
     * `getUserMedia`, which the client reports itself.
     *
     * Opens the system picker, or the camera when the page asks to capture, for a file input.
     */
    private inner class MainChromeClient : HostChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            val audioOnly = request.resources.toList() == AUDIO_ONLY.toList()
            when {
                !audioOnly || !request.origin.isOwnOrigin() || isFinishing || isDestroyed -> request.deny()
                checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED -> request.grant(AUDIO_ONLY)
                else -> {
                    pendingAudio?.deny() // one dialog at a time: the newer request replaces it
                    pendingAudio = request
                    requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), AUDIO_PERMISSION_REQUEST)
                }
            }
        }

        override fun onPermissionRequestCanceled(request: PermissionRequest) {
            if (pendingAudio === request) pendingAudio = null
        }

        override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
            // One chooser at a time: a second request is answered with "nothing chosen" at once.
            if (pendingChooser != null || isFinishing || isDestroyed) {
                callback.onReceiveValue(null)
                return true
            }
            pendingChooser = callback
            Log.i(DefsApp.TAG, "Chooser opened: mode ${params.mode}, capture ${params.isCaptureEnabled}")
            File(cacheDir, SHRUNK_DIR).listFiles()?.forEach(File::delete) // the page has read the earlier ones
            val intent = if (params.isCaptureEnabled) cameraIntent() else params.createIntent()
            try {
                startActivityForResult(intent, CHOOSER_REQUEST)
            } catch (_: ActivityNotFoundException) {
                finishChooser(null)
            }
            return true
        }
    }

    /** An intent for the camera to write one photo to a fresh cache file that only our FileProvider shares. */
    private fun cameraIntent(): Intent {
        val directory = File(cacheDir, CAMERA_DIR).apply { mkdirs() }
        directory.listFiles()?.forEach(File::delete) // photos of earlier choosers are no longer needed
        val file = File(directory, "photo-${SystemClock.elapsedRealtime()}.jpg")
        cameraFile = file
        val uri = cacheFileUri(file)
        return Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
            putExtra(MediaStore.EXTRA_OUTPUT, uri)
            clipData = ClipData.newRawUri("", uri)
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }

    @Deprecated("The Activity result API needs a ComponentActivity; this Activity answers the file chooser with CHOOSER_REQUEST")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != CHOOSER_REQUEST) return
        val photo = cameraFile
        val chosen = if (photo != null) {
            photo.takeIf { resultCode == RESULT_OK && it.length() > 0 }?.let { arrayOf(cacheFileUri(it)) }
        } else {
            pickedUris(resultCode, data)
        }
        Log.i(DefsApp.TAG, "Chooser returned ${chosen?.size ?: 0} file(s)")
        val maxSide = (application as DefsApp).photoMaxSide
        if (chosen.isNullOrEmpty() || maxSide == null) {
            finishChooser(chosen)
            return
        }
        // Photos are shrunk here, where the decoder can skip most of a 12-megapixel JPEG, so the
        // page gets small images; anything else (a PDF, audio) passes through unchanged.
        val shrinker = PhotoShrinker(this, maxSide, File(cacheDir, SHRUNK_DIR))
        val started = SystemClock.elapsedRealtime()
        Thread({
            val shrunk = chosen.map { uri -> shrinker.shrink(uri)?.let(::cacheFileUri) ?: uri }.toTypedArray()
            Log.i(DefsApp.TAG, "Chooser answered ${shrunk.size} file(s) after ${SystemClock.elapsedRealtime() - started} ms")
            main.post { finishChooser(shrunk) }
        }, "defs-photo-shrink").start()
    }

    /**
     * The files a picker returned. A picker that allows several (the page's `multiple`) answers with
     * a ClipData, even for one file, which `FileChooserParams.parseResult` does not read.
     */
    private fun pickedUris(resultCode: Int, data: Intent?): Array<Uri>? {
        if (resultCode != RESULT_OK || data == null) return null
        val clip = data.clipData
        if (clip != null && clip.itemCount > 0) return Array(clip.itemCount) { clip.getItemAt(it).uri }
        return data.data?.let { arrayOf(it) }
    }

    /** Answers the pending file chooser, if any, with [chosen] (null: nothing chosen); every chooser is answered once. */
    private fun finishChooser(chosen: Array<Uri>?) {
        val callback = pendingChooser ?: return
        pendingChooser = null
        if (chosen == null) cameraFile?.delete()
        cameraFile = null
        callback.onReceiveValue(chosen)
    }

    private companion object {
        const val ANKI_PERMISSION_REQUEST = 1
        const val AUDIO_PERMISSION_REQUEST = 2
        const val CHOOSER_REQUEST = 3
        const val NOTIFICATION_PERMISSION_REQUEST = 4
        const val NOTIFICATION_PERMISSION_ASKED = "notification-permission-asked"
        const val CAMERA_DIR = "camera"
        const val SHRUNK_DIR = "shrunk"
        val AUDIO_ONLY = arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
    }
}
