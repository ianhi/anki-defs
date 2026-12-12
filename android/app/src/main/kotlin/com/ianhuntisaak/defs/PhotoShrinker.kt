package com.ianhuntisaak.defs

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.SystemClock
import android.util.Log
import java.io.File
import java.io.IOException
import kotlin.math.max

/**
 * Downscales a picked or captured photo before the page sees it. The decoder reads the JPEG at a
 * fraction of its size (`inSampleSize`), so a 12-megapixel photo is never built in memory; the
 * result is upright (EXIF orientation applied) and its longest side is at most [maxSide]. The page
 * still runs its own compression, now on a small image. Anything that is not an image, or that
 * fails to decode, is passed through unchanged.
 */
class PhotoShrinker(private val context: Context, private val maxSide: Int, private val outDir: File) {
    /** [uri] shrunk into a new file of [outDir], or null to use [uri] as it is. Blocks: call off the main thread. */
    fun shrink(uri: Uri): File? {
        val type = context.contentResolver.getType(uri) ?: (if (uri.path?.endsWith(".jpg") == true) "image/jpeg" else null)
        if (type?.startsWith("image/") != true || type == "image/gif") return null
        val started = SystemClock.elapsedRealtime()
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            open(uri) { BitmapFactory.decodeStream(it, null, bounds) }
            val longest = max(bounds.outWidth, bounds.outHeight)
            if (longest <= 0) return null
            if (longest <= maxSide && type == "image/jpeg") return null
            var sample = 1
            while (longest / (sample * 2) >= maxSide) sample *= 2
            val decoded = open(uri) { BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample }) } ?: return null
            val upright = scaleAndRotate(decoded, orientation(uri))
            outDir.mkdirs()
            val out = File(outDir, "photo-${SystemClock.elapsedRealtimeNanos()}.jpg")
            out.outputStream().use { upright.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, it) }
            Log.i(DefsApp.TAG, "Photo ${bounds.outWidth}x${bounds.outHeight} -> ${upright.width}x${upright.height} in ${SystemClock.elapsedRealtime() - started} ms")
            upright.recycle()
            out
        } catch (e: IOException) {
            Log.w(DefsApp.TAG, "Photo not shrunk (${e.message}); passed through")
            null
        } catch (e: OutOfMemoryError) {
            Log.w(DefsApp.TAG, "Photo not shrunk (out of memory); passed through")
            null
        }
    }

    private fun <T> open(uri: Uri, read: (java.io.InputStream) -> T): T =
        (context.contentResolver.openInputStream(uri) ?: throw IOException("cannot open $uri")).use(read)

    private fun orientation(uri: Uri): Int = try {
        open(uri) { ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL) }
    } catch (_: IOException) {
        ExifInterface.ORIENTATION_NORMAL
    }

    /** [bitmap] scaled so its longest side is at most [maxSide], and turned upright. */
    private fun scaleAndRotate(bitmap: Bitmap, orientation: Int): Bitmap {
        val scale = minOf(1f, maxSide.toFloat() / max(bitmap.width, bitmap.height))
        val matrix = Matrix().apply {
            postScale(scale, scale)
            when (orientation) {
                ExifInterface.ORIENTATION_ROTATE_90 -> postRotate(90f)
                ExifInterface.ORIENTATION_ROTATE_180 -> postRotate(180f)
                ExifInterface.ORIENTATION_ROTATE_270 -> postRotate(270f)
                ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> postScale(-1f, 1f)
                ExifInterface.ORIENTATION_FLIP_VERTICAL -> postScale(1f, -1f)
                ExifInterface.ORIENTATION_TRANSPOSE -> { postRotate(90f); postScale(-1f, 1f) }
                ExifInterface.ORIENTATION_TRANSVERSE -> { postRotate(270f); postScale(-1f, 1f) }
            }
        }
        if (matrix.isIdentity) return bitmap
        val result = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
        if (result !== bitmap) bitmap.recycle()
        return result
    }

    private companion object {
        const val JPEG_QUALITY = 90
    }
}
