package com.ianhuntisaak.defs.core.shared

import java.io.File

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

/** An [AssetSource] over a directory tree; refuses paths that leave [root]. */
class DirectoryAssetSource(root: File) : AssetSource {
    private val root: File = root.canonicalFile

    override fun read(path: String): ByteArray? =
        inside(path)?.takeIf { it.isFile }?.readBytes()

    override fun list(directory: String): List<String> =
        inside(directory)?.takeIf { it.isDirectory }?.list()?.sorted().orEmpty()

    private fun inside(path: String): File? =
        File(root, path).canonicalFile.takeIf { it.toPath().startsWith(root.toPath()) }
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

    override fun list(directory: String): List<String> = when {
        directory.startsWith("shared/") -> shared.list(directory.removePrefix("shared/"))
        directory.startsWith("web/") -> web.list(directory.removePrefix("web/"))
        else -> emptyList()
    }
}
