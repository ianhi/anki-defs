package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError

import com.ianhuntisaak.defs.core.text.trimSpace
import io.ktor.http.ContentType
import io.ktor.http.content.PartData
import io.ktor.http.content.forEachPart
import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.contentType
import io.ktor.server.request.receiveMultipart
import io.ktor.utils.io.readRemaining
import kotlinx.io.readByteArray
import java.io.IOException

/**
 * A multipart request read whole: its text fields and the files uploaded under the field names the
 * route asked for. Matches what the Python routes read from `request.forms` and `request.files`.
 */
class MultipartForm internal constructor(
    private val fields: Map<String, String>,
    private val files: Map<String, List<ByteArray>>,
) {
    /** Whether the form has a text field [name], even an empty one. */
    fun has(name: String): Boolean = name in fields

    /** The text field [name] with surrounding whitespace removed, `""` when absent (the last one wins). */
    fun field(name: String): String = fields[name]?.let(String::trimSpace).orEmpty()

    /** Every file uploaded under [name], in order; each holds at most the limit given to [receiveForm] plus one byte. */
    fun files(name: String): List<ByteArray> = files[name].orEmpty()

    /** The last file uploaded under [name]. */
    fun file(name: String): ByteArray? = files[name]?.lastOrNull()
}

/** Whether the request body is multipart (`multipart/form-data`). */
fun ApplicationCall.isMultipart(): Boolean = request.contentType().match(ContentType.MultiPart.Any)

/**
 * Reads the multipart body. A file under [fileLimits]'s field name is read up to its limit plus one
 * byte, so an oversize file is told from one that fits without holding all of it; a file under any
 * other name is skipped. A part without a file name is a text field.
 */
suspend fun ApplicationCall.receiveForm(fileLimits: Map<String, Long>): MultipartForm {
    val fields = mutableMapOf<String, String>()
    val files = mutableMapOf<String, MutableList<ByteArray>>()
    try {
        receiveMultipart().forEachPart { part ->
            try {
                val name = part.name
                when {
                    name == null -> Unit
                    part is PartData.FormItem -> fields[name] = part.value
                    part is PartData.FileItem && !part.originalFileName.isNullOrEmpty() -> {
                        val limit = fileLimits[name]
                        if (limit != null) {
                            files.getOrPut(name) { mutableListOf() } += part.provider().readRemaining(limit + 1).readByteArray()
                        }
                    }
                    else -> Unit
                }
            } finally {
                part.dispose()
            }
        }
    } catch (e: IOException) {
        throw ClientError(400, "request body is not valid multipart form data")
    }
    return MultipartForm(fields, files)
}
