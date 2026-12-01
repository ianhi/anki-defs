package com.ianhuntisaak.defs

import android.content.res.AssetManager
import com.ianhuntisaak.defs.core.shared.AssetSource
import java.io.FileNotFoundException

/** The APK's assets (`shared/…`, `web/…`, staged by Gradle's `stageAssets`). */
class AndroidAssetSource(private val assets: AssetManager) : AssetSource {
    override fun read(path: String): ByteArray? =
        try {
            assets.open(path).use { it.readBytes() }
        } catch (_: FileNotFoundException) {
            null
        }

    override fun list(directory: String): List<String> = assets.list(directory)?.sorted().orEmpty()
}
