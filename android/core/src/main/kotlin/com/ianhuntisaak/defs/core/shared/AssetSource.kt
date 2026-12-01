package com.ianhuntisaak.defs.core.shared

import java.io.File

/**
 * Read-only access to the bundled files: `shared/…` (prompts, languages, data) and `web/…` (the
 * built client). On Android these are APK assets; in tests and tools, a directory.
 */
fun interface AssetSource {
    /** The file's bytes, or null when there is no such file. [path] is relative, `/`-separated. */
    fun read(path: String): ByteArray?
}

/** An [AssetSource] over a directory tree; refuses paths that leave [root]. */
class DirectoryAssetSource(root: File) : AssetSource {
    private val root: File = root.canonicalFile

    override fun read(path: String): ByteArray? {
        val file = File(root, path).canonicalFile
        if (!file.toPath().startsWith(root.toPath()) || !file.isFile) return null
        return file.readBytes()
    }
}

/** Serves `shared/…` and `web/…` from two separate directories (the repo layout). */
class RepoAssetSource(sharedDir: File, webDir: File) : AssetSource {
    private val shared = DirectoryAssetSource(sharedDir)
    private val web = DirectoryAssetSource(webDir)

    override fun read(path: String): ByteArray? = when {
        path.startsWith("shared/") -> shared.read(path.removePrefix("shared/"))
        path.startsWith("web/") -> web.read(path.removePrefix("web/"))
        else -> null
    }
}
