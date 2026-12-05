package com.ianhuntisaak.defs.core.language

import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.text.trimSpace

/** Only the first particles of a language's list count. */
private const val MAX_PARTICLES = 20

/**
 * [word] without its leading article or particle of this language (`skipParticles` of its file),
 * or null when it has none, or nothing would be left. The first matching particle is removed once,
 * compared in lowercase against a literal space; the rest keeps its spelling. Matches
 * `_helpers.strip_article`.
 */
fun LanguageDefinition.withoutLeadingParticle(word: String): String? {
    val configured = sentenceAnalysis.skipParticles
    if (configured.isEmpty()) return null
    val lower = word.lowercase()
    for (particle in configured.split(',').take(MAX_PARTICLES)) {
        val prefix = particle.trimSpace().lowercase() + " "
        if (lower.startsWith(prefix) && word.codePointCount(0, word.length) > prefix.codePointCount(0, prefix.length)) {
            return word.substring(word.offsetByCodePoints(0, prefix.codePointCount(0, prefix.length)))
        }
    }
    return null
}
