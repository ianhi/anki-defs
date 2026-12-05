package com.ianhuntisaak.defs.core.shared

/**
 * Read-only access to the bundled files: `shared/…` (prompts, languages, data) and `web/…` (the
 * built client). On Android these are APK assets; in tests and tools, a directory.
 */
fun interface AssetSource {
    /** The file's bytes, or null when there is no such file. [path] is relative, `/`-separated. */
    fun read(path: String): ByteArray?

    /** The names of the entries directly inside [directory], sorted; empty when there is none or the source cannot list. */
    fun list(directory: String): List<String> = emptyList()
}

/** The file's text (UTF-8), or null when there is no such file. */
fun AssetSource.readText(path: String): String? = read(path)?.decodeToString()
