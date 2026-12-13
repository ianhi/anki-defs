package com.ianhuntisaak.defs

import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.util.Log
import java.util.UUID

/**
 * "Defs" in another app's text-selection menu (`ACTION_PROCESS_TEXT`), or shared text (Share →
 * Defs, `ACTION_SEND`): the client's popup page in a floating window over that app. Android passes only the selected characters, never the
 * text around them. The selection goes to the page in the URL fragment (never sent to the
 * server); `run=1` only on an intent's first load, since choosing "Defs" is the tap that pays for
 * one lookup: a recreated Activity or a renderer restart loads the page without it. A tap
 * outside does not close the window (a finished card must not be lost to a stray tap); Back or
 * the page's Close does, and closing cancels a lookup still streaming.
 */
class LookupActivity : WebHostActivity() {
    private data class Selection(val id: String, val text: String)

    private var selection: Selection? = null

    /** The next page load starts the lookup: true only until the intent's first load. */
    private var runPending = false

    override fun onCreate(savedInstanceState: Bundle?) {
        selection = readSelection(intent)
        runPending = savedInstanceState == null
        super.onCreate(savedInstanceState) // shows "Starting…" and waits for the server
        setFinishOnTouchOutside(false)
        sizeWindow()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val next = readSelection(intent)
        // The same text chosen again while the popup is open is not a new lookup.
        if (next == null || next.text == selection?.text) return
        setIntent(intent)
        selection = next
        runPending = true
        webView?.loadUrl(pageUrl())
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        sizeWindow()
    }

    /** About 92% of the screen's width and 70% of its height, over the app behind. */
    private fun sizeWindow() {
        val metrics = resources.displayMetrics
        window.setLayout((metrics.widthPixels * WIDTH_SHARE).toInt(), (metrics.heightPixels * HEIGHT_SHARE).toInt())
    }

    /**
     * `/popup?i=<id>#id=…&text=…&run=1`. The query (only the random id) makes each selection a
     * new page load; the text stays in the fragment. A selection longer than
     * `popupSelectionChars` goes as its length (`long=`), and the page says to select less.
     */
    override fun pageUrl(): String {
        val path = hostPath("popupPath") ?: "/popup"
        val current = selection ?: return "${DefsApp.ORIGIN}$path"
        val cap = hostData?.optInt("popupSelectionChars", DEFAULT_SELECTION_CHARS) ?: DEFAULT_SELECTION_CHARS
        val fragment = Uri.Builder().appendQueryParameter("id", current.id)
        val length = current.text.codePointCount(0, current.text.length)
        if (length > cap) fragment.appendQueryParameter("long", length.toString()) else fragment.appendQueryParameter("text", current.text)
        if (runPending) fragment.appendQueryParameter("run", "1")
        runPending = false
        return "${DefsApp.ORIGIN}$path?i=${current.id}#${fragment.build().encodedQuery}"
    }

    override fun onBackAtRoot() {
        finish()
    }

    override fun onHostPath(path: String?): Boolean {
        if (path != null && path == hostPath("popupClosePath")) {
            finish()
            return true
        }
        return super.onHostPath(path)
    }

    private fun readSelection(intent: Intent?): Selection? {
        val shared = intent?.action == Intent.ACTION_SEND
        val raw = intent?.getCharSequenceExtra(if (shared) Intent.EXTRA_TEXT else Intent.EXTRA_PROCESS_TEXT)?.toString()
        val text = raw?.let { if (shared) sharedText(it) else it.trim() }
        if (text.isNullOrEmpty()) {
            Log.i(DefsApp.TAG, "Popup opened without selected text")
            return null
        }
        return Selection(UUID.randomUUID().toString(), text)
    }

    private companion object {
        private val QUOTES = mapOf('"' to '"', '\u201C' to '\u201D', '\u00AB' to '\u00BB')

        /** Chrome shares a selection as `"text"` followed by a link to it: keep only the text. */
        fun sharedText(raw: String): String {
            var text = raw.trim()
            while (true) {
                val cut = text.indexOfLast { it.isWhitespace() }
                val last = text.substring(cut + 1)
                if (!last.startsWith("https://") && !last.startsWith("http://")) break
                text = if (cut < 0) "" else text.substring(0, cut).trim()
            }
            val close = QUOTES[text.firstOrNull()]
            if (text.length >= 2 && close != null && text.last() == close) text = text.substring(1, text.length - 1).trim()
            return text
        }

        const val WIDTH_SHARE = 0.92
        const val HEIGHT_SHARE = 0.7

        /** `android-host.json` `popupSelectionChars`, if the file cannot be read. */
        const val DEFAULT_SELECTION_CHARS = 500
    }
}
