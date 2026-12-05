package com.ianhuntisaak.defs.core.reader

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * The input caps of the Reader routes, from the `input` and `reader` sections of
 * `shared/data/limits.json` (parse it with [parse]). Each is a 400 before anything is stored or
 * any AI call is made. Matches the `MAX_*` constants of `routes/_limits.py` the Reader uses.
 */
class ReaderLimits(
    val languageCodeChars: Int,
    val deckNameChars: Int,
    val nameSurfaceChars: Int,
    val markSurfaceChars: Int,
    val textTitleChars: Int,
    val textPageChars: Int,
    /** Pages of one Text. */
    val textPages: Int,
    /** Characters of a page's text and its translation together, per direction. */
    val translateChars: Int,
    val photoBytes: Long,
    val pdfFileBytes: Long,
    val recordingBytes: Long,
    /** Photos or pasted pages in one add request. */
    val pagesPerAdd: Int,
    val recordingLabelChars: Int,
) {
    @Serializable
    private class Input(
        val languageCodeChars: Int,
        val deckNameChars: Int,
        val nameSurfaceChars: Int,
        val markSurfaceChars: Int,
        val textTitleChars: Int,
        val textPageChars: Int,
        val textPages: Int,
        val translateChars: Int,
        val photoBytes: Long,
        val pdfFileBytes: Long,
        val recordingBytes: Long,
    )

    @Serializable
    private class Reader(val pagesPerAddMax: Int, val recordingLabelMaxChars: Int)

    @Serializable
    private class File(val input: Input, val reader: Reader)

    companion object {
        fun parse(limitsJson: String): ReaderLimits {
            val file = Json { ignoreUnknownKeys = true }.decodeFromString<File>(limitsJson)
            val input = file.input
            return ReaderLimits(
                languageCodeChars = input.languageCodeChars,
                deckNameChars = input.deckNameChars,
                nameSurfaceChars = input.nameSurfaceChars,
                markSurfaceChars = input.markSurfaceChars,
                textTitleChars = input.textTitleChars,
                textPageChars = input.textPageChars,
                textPages = input.textPages,
                translateChars = input.translateChars,
                photoBytes = input.photoBytes,
                pdfFileBytes = input.pdfFileBytes,
                recordingBytes = input.recordingBytes,
                pagesPerAdd = file.reader.pagesPerAddMax,
                recordingLabelChars = file.reader.recordingLabelMaxChars,
            )
        }
    }
}
