package com.ianhuntisaak.defs.core.text

/**
 * Orders strings by code point, as Python's `sorted()` does. `String.compareTo` compares UTF-16
 * units, which puts a supplementary character (a surrogate, 0xD800 and up) before U+E000..U+FFFF.
 */
val CodePointOrder: Comparator<String> = Comparator { a, b ->
    var i = 0
    var j = 0
    while (i < a.length && j < b.length) {
        val x = a.codePointAt(i)
        val y = b.codePointAt(j)
        if (x != y) return@Comparator x.compareTo(y)
        i += Character.charCount(x)
        j += Character.charCount(y)
    }
    (a.length - i).compareTo(b.length - j)
}
