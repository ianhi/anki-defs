package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

private val CHARREF = Regex("""&(#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\u000c <&#;]{1,32};?)""")

/** HTML5 named references as the spec spells them: with the `;`, or without it for the legacy names. */
private val namedReferences: Map<String, String> by lazy {
    unicodeTable.getValue("htmlEntities").jsonObject.mapValues { it.value.jsonPrimitive.content }
}

/** Numeric references the HTML standard remaps (Windows-1252 look-alikes, NUL and CR). */
private val remapped: Map<Int, String> = mapOf(
    0x00 to "�", 0x0D to "\r", 0x80 to "€", 0x81 to "\u0081", 0x82 to "‚", 0x83 to "ƒ",
    0x84 to "„", 0x85 to "…", 0x86 to "†", 0x87 to "‡", 0x88 to "ˆ", 0x89 to "‰",
    0x8A to "Š", 0x8B to "‹", 0x8C to "Œ", 0x8D to "\u008D", 0x8E to "Ž", 0x8F to "\u008F",
    0x90 to "\u0090", 0x91 to "‘", 0x92 to "’", 0x93 to "“", 0x94 to "”", 0x95 to "•",
    0x96 to "–", 0x97 to "—", 0x98 to "˜", 0x99 to "™", 0x9A to "š", 0x9B to "›",
    0x9C to "œ", 0x9D to "\u009D", 0x9E to "ž", 0x9F to "Ÿ",
)

/** Code points the standard drops: most controls and the noncharacters. */
private fun Int.isDroppedByUnescape(): Boolean =
    this in 0x1..0x8 || this == 0xB || this in 0xE..0x1F || this in 0x7F..0x9F ||
        this in 0xFDD0..0xFDEF || (this and 0xFFFF) >= 0xFFFE

/**
 * Unescapes every HTML5 named and numeric character reference, including the
 * legacy names without a `;` and the standard's repairs of invalid numeric references. Matches
 * `html.unescape`.
 */
fun String.unescapeHtml(): String {
    if ('&' !in this) return this
    return CHARREF.replace(this) { match ->
        val ref = match.groupValues[1]
        if (ref[0] == '#') numericReference(ref) else namedReference(ref)
    }
}

private fun numericReference(ref: String): String {
    val hex = ref[1] == 'x' || ref[1] == 'X'
    val number = ref.trimEnd(';').substring(if (hex) 2 else 1).toBigInteger(if (hex) 16 else 10)
    // Anything too large for an Int is beyond U+10FFFF like any other oversized reference.
    val code = if (number.bitLength() > 31) Int.MAX_VALUE else number.toInt()
    return when {
        code in remapped -> remapped.getValue(code)
        code in 0xD800..0xDFFF || code > 0x10FFFF -> "�"
        code.isDroppedByUnescape() -> ""
        else -> String(Character.toChars(code))
    }
}

/** The name's text; an unknown name stays as written, except that its longest known prefix still resolves. */
private fun namedReference(ref: String): String {
    namedReferences[ref]?.let { return it }
    for (end in ref.length - 1 downTo 2) {
        namedReferences[ref.substring(0, end)]?.let { return it + ref.substring(end) }
    }
    return "&$ref"
}
