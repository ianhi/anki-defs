package com.ianhuntisaak.defs

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.provider.MediaStore
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.webkit.CookieManager
import android.webkit.JsResult
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import android.window.OnBackInvokedDispatcher
import com.ianhuntisaak.defs.core.server.ApiToken
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONException
import org.json.JSONObject

/**
 * The WebView host: a splash until the backend answers `/api/health`, then the client.
 * Back goes up one level in the client; at the root it backgrounds the app (never `finish()`:
 * leaving must not drop paid work).
 */
class MainActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private var webView: WebView? = null
    private var lastRendererRecovery = 0L
    private var visible = false

    /** The page's microphone request while Android's own permission dialog is open. */
    private var pendingAudio: PermissionRequest? = null

    /** The page's file chooser while the system picker or camera is open: answered exactly once. */
    private var pendingChooser: ValueCallback<Array<Uri>>? = null

    /** The cache file the camera is writing to; set only with [pendingChooser]. */
    private var cameraFile: File? = null

    /** Whether AnkiDroid access was granted when the page last loaded; a grant made in Android's settings reloads it. */
    private var ankiGrantedAtLoad = false

    /** The phone's free voice for the page; made with the WebView, shut down with the Activity. */
    private var speech: PhoneSpeech? = null

    /** The page paths the host acts on instead of loading (`shared/data/android-host.json`); null if unreadable. */
    private val hostPaths: JSONObject? by lazy {
        try {
            assets.open(ANDROID_HOST_DATA).use { JSONObject(it.readBytes().decodeToString()) }
        } catch (e: IOException) {
            Log.e(DefsApp.TAG, "Could not read $ANDROID_HOST_DATA", e)
            null
        } catch (e: JSONException) {
            Log.e(DefsApp.TAG, "Could not parse $ANDROID_HOST_DATA", e)
            null
        }
    }

    private fun hostPath(name: String): String? = hostPaths?.optString(name)?.ifEmpty { null }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(DefsApp.TAG, "Defs started")
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        showMessage("Starting…")
        matchBarIconsToTheme() // needs the decor view that setContentView creates
        registerBack()
        requestAnkiPermission()
        Thread(::waitForServer, "defs-health-wait").start()
    }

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
        main.removeCallbacksAndMessages(null)
        pendingAudio?.deny()
        pendingAudio = null
        finishChooser(null)
        speech?.shutdown()
        speech = null
        webView?.destroy()
        webView = null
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

    /** Polls the free health route, at most [HEALTH_TIMEOUT_MS]; never any other route. */
    private fun waitForServer() {
        val app = application as DefsApp
        val deadline = SystemClock.elapsedRealtime() + HEALTH_TIMEOUT_MS
        while (SystemClock.elapsedRealtime() < deadline) {
            when (val state = app.serverState) {
                is DefsApp.ServerState.Failed -> {
                    main.post { showMessage(state.message) }
                    return
                }
                is DefsApp.ServerState.Running -> if (healthOk(state.token)) {
                    main.post(::showClient)
                    return
                }
                DefsApp.ServerState.Starting -> Unit
            }
            SystemClock.sleep(HEALTH_POLL_MS)
        }
        main.post { showMessage("The Defs server did not start. Close and reopen the app.") }
    }

    private fun healthOk(token: ApiToken): Boolean {
        val conn = URL("${DefsApp.ORIGIN}/api/health").openConnection() as HttpURLConnection
        return try {
            conn.setRequestProperty("Authorization", "Bearer ${token.value}")
            conn.connectTimeout = 1000
            conn.readTimeout = 1000
            conn.responseCode == 200
        } catch (_: IOException) {
            false
        } finally {
            conn.disconnect()
        }
    }

    /**
     * Android 15+ draws apps edge to edge; pad our content by the system bars, the display
     * cutout and the keyboard so the client lays out inside the visible area. A WebView ignores
     * its own padding, so the padding goes on a container around [view].
     */
    private fun fitInsets(view: View): View = FrameLayout(this).apply {
        addView(view, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val types = WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime()
                val i = insets.getInsets(types)
                v.setPadding(i.left, i.top, i.right, i.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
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

    private fun showMessage(text: String) {
        val label = TextView(this).apply {
            this.text = text
            gravity = Gravity.CENTER
            setPadding(48, 48, 48, 48)
        }
        setContentView(fitInsets(label))
    }

    private fun showClient() {
        if (isDestroyed) return
        val token = (application as DefsApp).serverState.let { (it as? DefsApp.ServerState.Running)?.token }
        if (token == null) {
            showMessage("The Defs server is not running. Close and reopen the app.")
            return
        }
        setApiCookie(token)
        ankiGrantedAtLoad = AnkiDroidContract.hasPermission(this)
        val view = newWebView()
        webView = view
        setContentView(fitInsets(view))
        view.loadUrl("${DefsApp.ORIGIN}/")
    }

    /** Gives the page the token for every request to our own origin; flushed before the page loads. */
    private fun setApiCookie(token: ApiToken) {
        val cookies = CookieManager.getInstance()
        cookies.setAcceptCookie(true)
        cookies.setCookie(DefsApp.ORIGIN, "${ApiToken.COOKIE_NAME}=${token.value}; Path=/; HttpOnly; SameSite=Strict")
        cookies.flush()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun newWebView(): WebView = WebView(this).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        webViewClient = HostClient()
        webChromeClient = HostChromeClient()
        hostPath("speechBridge")?.let { bridge ->
            val phoneSpeech = speech ?: PhoneSpeech(this@MainActivity).also { speech = it }
            phoneSpeech.attach(this, bridge)
        }
    }

    /**
     * Shows the client's `window.confirm` as a native dialog. Without it a WebView answers every
     * confirm with false, so each action that asks first (delete a page, bulk add, a paid
     * estimate) would silently do nothing. Back or a tap outside answers false.
     *
     * Grants the microphone, and nothing else, to our own origin for the Reader's recordings,
     * asking Android for `RECORD_AUDIO` the first time. A refusal reaches the page as a failed
     * `getUserMedia`, which the client reports itself.
     *
     * Opens the system picker, or the camera when the page asks to capture, for a file input.
     */
    private inner class HostChromeClient : WebChromeClient() {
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

        override fun onJsConfirm(view: WebView, url: String?, message: String?, result: JsResult): Boolean {
            if (isFinishing || isDestroyed) {
                result.cancel()
                return true
            }
            AlertDialog.Builder(this@MainActivity)
                .setMessage(message)
                .setPositiveButton(android.R.string.ok) { _, _ -> result.confirm() }
                .setNegativeButton(android.R.string.cancel) { _, _ -> result.cancel() }
                .setOnCancelListener { result.cancel() }
                .show()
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

    private inner class HostClient : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            // Only our own origin loads inside the app: compared as a URL, since a prefix of the
            // text also matches `http://127.0.0.1:28737@evil.example/`.
            if (!request.url.isOwnOrigin()) return true
            if (!request.isForMainFrame) return false
            when (request.url.path) {
                hostPath("appSettingsPath") -> openAppSettings()
                hostPath("debugReportPath") -> shareDebugReport()
                hostPath("speechSettingsPath") -> openSpeechSettings()
                else -> return false
            }
            return true
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            Log.w(DefsApp.TAG, "WebView renderer gone (crashed=${detail.didCrash()})")
            if (view === webView) webView = null
            view.destroy()
            val now = SystemClock.elapsedRealtime()
            // At most one recovery a minute, so a crashing page cannot loop.
            if (lastRendererRecovery == 0L || now - lastRendererRecovery > RENDERER_RECOVERY_MS) {
                lastRendererRecovery = now
                showClient()
            } else {
                showMessage("The page stopped twice in a minute. Close and reopen the app.")
            }
            return true
        }
    }

    /** Android's settings screen for this app, where a permission refused for good is allowed again. */
    private fun openAppSettings() {
        val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null))
        try {
            startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            Log.w(DefsApp.TAG, "No app settings screen on this device", e)
        }
    }

    /** Android's text-to-speech settings, where the phone voice for a language is installed or chosen. */
    private fun openSpeechSettings() {
        try {
            startActivity(Intent(SPEECH_SETTINGS_ACTION))
        } catch (e: ActivityNotFoundException) {
            Log.w(DefsApp.TAG, "No text-to-speech settings screen on this device", e)
            openAppSettings()
        }
    }

    /** Builds the debug report off the main thread, then opens the share sheet (Copy, mail, Drive…). */
    private fun shareDebugReport() {
        val app = application as DefsApp
        Thread({
            val report = DebugReport.build(this, app.diagnostics, KeystoreSecretStore(this))
            main.post {
                if (isFinishing || isDestroyed) return@post
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_SUBJECT, "Defs debug report")
                    putExtra(Intent.EXTRA_TEXT, report)
                }
                startActivity(Intent.createChooser(send, "Share debug report"))
            }
        }, "defs-debug-report").start()
    }

    private fun Uri.isOwnOrigin(): Boolean = scheme == DefsApp.SCHEME && host == DefsApp.HOST && port == DefsApp.PORT

    private fun registerBack() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, ::handleBack)
        }
    }

    // Android 13+ never calls this (registerBack's callback handles Back there); it serves
    // Android 8-12, which have no OnBackInvokedDispatcher.
    @Deprecated("Back before Android 13; see registerBack")
    @SuppressLint("GestureBackNavigation")
    override fun onBackPressed() = handleBack()

    private fun handleBack() {
        val view = webView
        if (view != null && view.canGoBack()) view.goBack() else moveTaskToBack(true)
    }

    private companion object {
        const val ANKI_PERMISSION_REQUEST = 1
        const val AUDIO_PERMISSION_REQUEST = 2
        const val CHOOSER_REQUEST = 3
        const val NOTIFICATION_PERMISSION_REQUEST = 4
        const val NOTIFICATION_PERMISSION_ASKED = "notification-permission-asked"
        const val CAMERA_DIR = "camera"
        const val SHRUNK_DIR = "shrunk"
        const val ANDROID_HOST_DATA = "shared/data/android-host.json"

        /** Not in the SDK's constants; every Android since 4.0 answers it with its TTS settings. */
        const val SPEECH_SETTINGS_ACTION = "com.android.settings.TTS_SETTINGS"
        val AUDIO_ONLY = arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
        const val HEALTH_TIMEOUT_MS = 15_000L
        const val HEALTH_POLL_MS = 200L
        const val RENDERER_RECOVERY_MS = 60_000L
    }
}
