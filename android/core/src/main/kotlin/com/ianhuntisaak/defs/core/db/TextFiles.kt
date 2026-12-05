package com.ianhuntisaak.defs.core.db

import java.io.IOException
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.UUID

/** A media type the Reader stores, with the extension its file gets. */
enum class FileType(val mime: String, val extension: String) {
    Pdf("application/pdf", "pdf"),
    Jpeg("image/jpeg", "jpg"),
    Png("image/png", "png"),
    Webp("image/webp", "webp"),
    Webm("audio/webm", "webm"),
    Ogg("audio/ogg", "ogg"),
    Mp4Audio("audio/mp4", "m4a"),
    Mpeg("audio/mpeg", "mp3"),
    Wav("audio/wav", "wav"),
    Aac("audio/aac", "aac"),
    ;

    companion object {
        fun fromMime(mime: String): FileType? = entries.find { it.mime == mime }
    }
}

private val SHA256_HEX = Regex("[0-9a-f]{64}")

/** A stored file: the SHA-256 of its bytes (lowercase hex) and its type. */
data class FileRef(val hash: String, val type: FileType) {
    init {
        require(SHA256_HEX.matches(hash)) { "not a SHA-256 hex digest" }
    }

    /** The file's name inside the files directory. */
    val fileName: String get() = "$hash.${type.extension}"
}

/** Bytes to store, already identified by [type] (never by a client-supplied Content-Type). */
class Upload(val bytes: ByteArray, val type: FileType)

/** SHA-256 of [data] as lowercase hex. Matches `text_files.file_hash`. */
@OptIn(ExperimentalStdlibApi::class)
fun fileHash(data: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(data).toHexString()

/** [FileType.Pdf] when [data] starts like a PDF, else null. Matches `text_files.sniff_pdf`. */
fun sniffPdf(data: ByteArray): FileType? = FileType.Pdf.takeIf { data.hasAscii(0, "%PDF") }

/** The image type from the first bytes (JPEG, PNG or WebP), else null. Matches `text_files.sniff_image`. */
fun sniffImage(data: ByteArray): FileType? = when {
    data.startsWith(0xFF, 0xD8, 0xFF) -> FileType.Jpeg
    data.startsWith(0x89, 'P'.code, 'N'.code, 'G'.code, 0x0D, 0x0A, 0x1A, 0x0A) -> FileType.Png
    data.hasAscii(0, "RIFF") && data.hasAscii(8, "WEBP") -> FileType.Webp
    else -> null
}

/** The audio type from the first bytes, else null. Matches `text_files.sniff_audio`. */
fun sniffAudio(data: ByteArray): FileType? {
    // An MPEG or AAC frame header starts with 11 sync bits; the layer bits tell the two apart.
    val frameLayer = if (data.size > 1 && data[0].toInt() and 0xFF == 0xFF) data[1].toInt() and 0xF6 else null
    return when {
        data.startsWith(0x1A, 0x45, 0xDF, 0xA3) -> FileType.Webm
        data.hasAscii(0, "OggS") -> FileType.Ogg
        data.hasAscii(4, "ftyp") -> FileType.Mp4Audio
        data.hasAscii(0, "ID3") || frameLayer == 0xF2 -> FileType.Mpeg
        data.hasAscii(0, "RIFF") && data.hasAscii(8, "WAVE") -> FileType.Wav
        frameLayer == 0xF0 -> FileType.Aac
        else -> null
    }
}

private fun ByteArray.startsWith(vararg prefix: Int): Boolean =
    size >= prefix.size && prefix.indices.all { this[it].toInt() and 0xFF == prefix[it] }

private fun ByteArray.hasAscii(offset: Int, text: String): Boolean =
    size >= offset + text.length && text.indices.all { this[offset + it].toInt() == text[it].code }

/**
 * Files kept for Texts (PDFs, page photos, audio): `<directory>/<sha256>.<ext>`, so equal
 * content is stored once. Whether a file is still referenced is [TextsStore]'s question; this
 * class only reads and writes bytes. Matches `text_files.py`.
 *
 * The directory is the app's private storage, so files get no extra permission handling.
 */
class TextFiles(private val directory: Path) {
    /** Writes the file unless it is already there; a reader never sees a half-written file. */
    fun save(upload: Upload): FileRef {
        val ref = FileRef(fileHash(upload.bytes), upload.type)
        val target = path(ref)
        if (Files.exists(target)) return ref
        Files.createDirectories(directory)
        val temp = directory.resolve("${ref.fileName}.${UUID.randomUUID()}$TEMP_SUFFIX")
        try {
            Files.write(temp, upload.bytes)
            Files.move(temp, target, StandardCopyOption.REPLACE_EXISTING)
        } finally {
            Files.deleteIfExists(temp)
        }
        return ref
    }

    /** The file's bytes; [java.nio.file.NoSuchFileException] when it is missing. */
    fun read(ref: FileRef): ByteArray = Files.readAllBytes(path(ref))

    fun path(ref: FileRef): Path = directory.resolve(ref.fileName)

    /** Deletes the file; the caller has checked that no row names it. */
    fun delete(ref: FileRef) {
        Files.deleteIfExists(path(ref))
    }

    /** The names of everything in the directory (none when it does not exist yet). */
    internal fun names(): List<String> =
        if (Files.isDirectory(directory)) {
            Files.list(directory).use { entries -> entries.map { it.fileName.toString() }.toList() }
        } else {
            emptyList()
        }

    internal fun deleteNamed(name: String) {
        Files.deleteIfExists(directory.resolve(name))
    }

    internal companion object {
        const val TEMP_SUFFIX = ".tmp"
    }
}

/** The file a directory entry named [name] is (`<64 hex>.<extension>`), or null for a leftover such as a temp file. */
internal fun fileRefOf(name: String): FileRef? {
    val (hash, extension) = name.split('.', limit = 2).takeIf { it.size == 2 } ?: return null
    val type = FileType.entries.find { it.extension == extension } ?: return null
    return if (SHA256_HEX.matches(hash)) FileRef(hash, type) else null
}
