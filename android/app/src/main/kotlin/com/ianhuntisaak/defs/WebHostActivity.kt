package com.ianhuntisaak.defs

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.webkit.CookieManager
import android.webkit.JsResult
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import android.window.OnBackInvokedDispatcher
import com.ianhuntisaak.defs.core.server.ApiToken
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONException
import org.json.JSONObject

/**
 * An Activity that shows the client in a WebView: "Starting…" until the backend answers
 * `/api/health`, then the page at [pageUrl] with the token cookie set. It keeps the WebView to
 * our own origin, answers `window.confirm`, acts on the host paths of `android-host.json`,
 * recovers once a minute from a renderer crash, and gives the page the phone's voice.
 */
abstract class WebHostActivity : Activity() {
    protected val main = Handler(Looper.getMainLooper())
    protected var webView: WebView? = null
        private set
    private var lastRendererRecovery = 0L

    /** The phone's free voice for the page; made with the WebView, shut down with the Activity. */
    private var speech: PhoneSpeech? = null

    /** `shared/data/android-host.json`: the page paths the host acts on instead of loading; null if unreadable. */
    protected val hostData: JSONObject? by lazy {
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

    protected fun hostPath(name: String): String? = hostData?.optString(name)?.ifEmpty { null }

    /** The page to load once the server answers (and again after a renderer crash). */
    protected abstract fun pageUrl(): String

    /** The system Back, after the page's own history (if any) is used up. */
    protected abstract fun onBackAtRoot()

    /** Called with the new WebView just before it loads [pageUrl]. */
    protected open fun onClientShown(view: WebView) = Unit

    /** The chrome client for a new WebView; [HostChromeClient] answers `window.confirm`. */
    protected open fun newChromeClient(): WebChromeClient = HostChromeClient()

    /** A navigation to one of our own paths that the host acts on; true when handled. */
    protected open fun onHostPath(path: String?): Boolean {
        when (path) {
            hostPath("appSettingsPath") -> openAppSettings()
            hostPath("debugReportPath") -> shareDebugReport()
            hostPath("speechSettingsPath") -> openSpeechSettings()
            else -> return false
        }
        return true
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        showMessage("Starting…")
        registerBack()
        Thread(::waitForServer, "defs-health-wait").start()
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        speech?.shutdown()
        speech = null
        webView?.destroy()
        webView = null
        super.onDestroy()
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

    protected fun showMessage(text: String) {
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
        val view = newWebView()
        webView = view
        setContentView(fitInsets(view))
        onClientShown(view)
        view.loadUrl(pageUrl())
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
        webChromeClient = newChromeClient()
        hostPath("speechBridge")?.let { bridge ->
            val phoneSpeech = speech ?: PhoneSpeech(this@WebHostActivity).also { speech = it }
            phoneSpeech.attach(this, bridge)
        }
    }

    /**
     * Shows the client's `window.confirm` as a native dialog. Without it a WebView answers every
     * confirm with false, so each action that asks first (delete a page, bulk add, a paid
     * estimate) would silently do nothing. Back or a tap outside answers false.
     */
    protected open inner class HostChromeClient : WebChromeClient() {
        override fun onJsConfirm(view: WebView, url: String?, message: String?, result: JsResult): Boolean {
            if (isFinishing || isDestroyed) {
                result.cancel()
                return true
            }
            AlertDialog.Builder(this@WebHostActivity)
                .setMessage(message)
                .setPositiveButton(android.R.string.ok) { _, _ -> result.confirm() }
                .setNegativeButton(android.R.string.cancel) { _, _ -> result.cancel() }
                .setOnCancelListener { result.cancel() }
                .show()
            return true
        }
    }

    private inner class HostClient : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            // Only our own origin loads inside the app: compared as a URL, since a prefix of the
            // text also matches `http://127.0.0.1:28737@evil.example/`.
            if (!request.url.isOwnOrigin()) return true
            if (!request.isForMainFrame) return false
            return onHostPath(request.url.path)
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

    protected fun Uri.isOwnOrigin(): Boolean = scheme == DefsApp.SCHEME && host == DefsApp.HOST && port == DefsApp.PORT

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
        if (view != null && view.canGoBack()) view.goBack() else onBackAtRoot()
    }

    private companion object {
        const val ANDROID_HOST_DATA = "shared/data/android-host.json"

        /** Not in the SDK's constants; every Android since 4.0 answers it with its TTS settings. */
        const val SPEECH_SETTINGS_ACTION = "com.android.settings.TTS_SETTINGS"
        const val HEALTH_TIMEOUT_MS = 15_000L
        const val HEALTH_POLL_MS = 200L
        const val RENDERER_RECOVERY_MS = 60_000L
    }
}
