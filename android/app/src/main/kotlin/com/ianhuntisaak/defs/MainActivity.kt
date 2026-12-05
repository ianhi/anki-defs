package com.ianhuntisaak.defs

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.net.Uri
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.webkit.CookieManager
import android.webkit.JsResult
import android.webkit.PermissionRequest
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

/**
 * The WebView host: a splash until the backend answers `/api/health`, then the client.
 * Back goes up one level in the client; at the root it backgrounds the app (never `finish()`:
 * leaving must not drop paid work).
 */
class MainActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private var webView: WebView? = null
    private var lastRendererRecovery = 0L

    /** The page's microphone request while Android's own permission dialog is open. */
    private var pendingAudio: PermissionRequest? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(DefsApp.TAG, "Defs started")
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        showMessage("Starting…")
        useDarkBarIcons() // needs the decor view that setContentView creates
        registerBack()
        requestAnkiPermission()
        Thread(::waitForServer, "defs-health-wait").start()
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        pendingAudio?.deny()
        pendingAudio = null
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

    /**
     * Asks once per launch for AnkiDroid's database permission when AnkiDroid is installed and
     * it is not yet granted. The client learns the result from `/api/anki/status`.
     */
    private fun requestAnkiPermission() {
        if (AnkiDroidContract.isInstalled(this) && !AnkiDroidContract.hasPermission(this)) requestPermissions(arrayOf(AnkiDroidContract.READ_WRITE_PERMISSION), ANKI_PERMISSION_REQUEST)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != AUDIO_PERMISSION_REQUEST) return
        val request = pendingAudio ?: return
        pendingAudio = null
        if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) request.grant(AUDIO_ONLY) else request.deny()
    }

    /** The client's background is light, so the status and navigation bar icons are dark. */
    private fun useDarkBarIcons() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(light, light)
        }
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
    }

    /**
     * Shows the client's `window.confirm` as a native dialog. Without it a WebView answers every
     * confirm with false, so each action that asks first (delete a page, bulk add, a paid
     * estimate) would silently do nothing. Back or a tap outside answers false.
     *
     * Grants the microphone, and nothing else, to our own origin for the Reader's recordings,
     * asking Android for `RECORD_AUDIO` the first time. A refusal reaches the page as a failed
     * `getUserMedia`, which the client reports itself.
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

    private inner class HostClient : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
            // Only our own origin loads inside the app: compared as a URL, since a prefix of the
            // text also matches `http://127.0.0.1:28737@evil.example/`.
            !request.url.isOwnOrigin()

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
        val AUDIO_ONLY = arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
        const val HEALTH_TIMEOUT_MS = 15_000L
        const val HEALTH_POLL_MS = 200L
        const val RENDERER_RECOVERY_MS = 60_000L
    }
}
