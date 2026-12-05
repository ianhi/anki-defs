package com.ianhuntisaak.defs

import android.content.Context
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File

/**
 * A content URI for [file] under the app's one FileProvider (manifest, `res/xml/file_paths.xml`),
 * which lends cache files to AnkiDroid (card media) and to the camera (photos). One provider for
 * both: two providers of the same class mix up their authorities, and a write through the second
 * fails with a `SecurityException`.
 */
internal fun Context.cacheFileUri(file: File): Uri = FileProvider.getUriForFile(this, "$packageName.files", file)
