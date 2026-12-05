package com.ianhuntisaak.defs.core.server

/** What a `Range` request header asks of a file of known size. */
sealed interface ByteRange {
    /** The bytes [first] to [last], both inclusive and inside the file. */
    data class Part(val first: Int, val last: Int) : ByteRange

    /** A range that starts past the end of the file (answered with 416). */
    data object Unsatisfiable : ByteRange

    companion object {
        private const val UNIT = "bytes="

        /**
         * The single range of [header] (`bytes=a-b`, `bytes=a-` or `bytes=-n`) for a file of [size]
         * bytes, clamped to the file. Null when the header is not one single byte range: the whole
         * file is served, as HTTP allows.
         */
        fun parse(header: String, size: Int): ByteRange? {
            val spec = header.trim().takeIf { it.startsWith(UNIT) }?.removePrefix(UNIT) ?: return null
            if (',' in spec) return null
            val (from, to) = spec.split('-', limit = 2).takeIf { it.size == 2 } ?: return null
            val first = from.trim().toLongOrNull()
            val last = to.trim().toLongOrNull()
            return when {
                first == null -> last?.let { suffix(it, size) }
                first >= size -> Unsatisfiable
                last != null && last < first -> null
                else -> Part(first.toInt(), minOf(last ?: (size - 1L), size - 1L).toInt())
            }
        }

        private fun suffix(length: Long, size: Int): ByteRange =
            if (length <= 0 || size == 0) Unsatisfiable else Part(maxOf(size - length, 0L).toInt(), size - 1)
    }
}
