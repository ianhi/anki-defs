package com.ianhuntisaak.defs.core.tts

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.IOException
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption
import java.nio.file.attribute.FileTime
import java.util.stream.Collectors
import kotlin.io.path.fileSize
import kotlin.io.path.getLastModifiedTime
import kotlin.io.path.isRegularFile
import kotlin.io.path.name

/**
 * The clips already paid for, by their card-media file name, so a clip previewed in chat is reused
 * when the card is added. The cache is an optimization: a file that cannot be read or written is a
 * miss, never an error. It keeps at most [maxBytes], evicting the least recently used first.
 * Matches the disk cache of `tts.py`.
 */
class SpeechCache(private val dir: Path, private val maxBytes: Long) {
    /** The clip stored as [name], marked as just used, or null. */
    suspend fun read(name: String): ByteArray? = withContext(Dispatchers.IO) {
        val path = dir.resolve(name)
        try {
            Files.readAllBytes(path).also { Files.setLastModifiedTime(path, FileTime.fromMillis(System.currentTimeMillis())) }
        } catch (_: IOException) {
            null
        }
    }

    /**
     * Stores [audio] as [name] (atomically) and evicts down to the size limit. Runs to completion
     * even when the caller is cancelled: the clip was paid for.
     */
    suspend fun write(name: String, audio: ByteArray) = withContext(NonCancellable + Dispatchers.IO) {
        try {
            Files.createDirectories(dir)
            val target = dir.resolve(name)
            val partial = dir.resolve("$name.tmp")
            Files.write(partial, audio)
            Files.move(partial, target, StandardCopyOption.REPLACE_EXISTING)
            evict(keep = target)
        } catch (_: IOException) {
            // The audio is still good; the next request pays again.
        }
    }

    private fun evict(keep: Path) {
        val files = Files.list(dir).use { stream -> stream.filter { it.isRegularFile() }.collect(Collectors.toList()) }
        var total = files.sumOf { it.fileSize() }
        for (file in files.sortedBy { it.getLastModifiedTime() }) {
            if (total <= maxBytes) break
            if (file.name == keep.name) continue
            try {
                total -= file.fileSize()
                Files.delete(file)
            } catch (_: IOException) {
                // An undeletable file stays; the next write tries again.
            }
        }
    }
}

/** One lock per key, held while a clip is being made, so two requests for one clip share a single provider call. */
internal class KeyedMutex {
    private class Entry(val mutex: Mutex = Mutex(), var holders: Int = 0)

    private val entries = HashMap<String, Entry>()

    suspend fun <T> withLock(key: String, block: suspend () -> T): T {
        val entry = synchronized(entries) { entries.getOrPut(key) { Entry() }.also { it.holders++ } }
        try {
            return entry.mutex.withLock { block() }
        } finally {
            synchronized(entries) { if (--entry.holders == 0) entries.remove(key) }
        }
    }
}
