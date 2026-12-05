package com.ianhuntisaak.defs.core.settings

import kotlinx.serialization.Serializable

/**
 * The graded reader's settings limits, the `story` section of `shared/data/limits.json`
 * (a section of [com.ianhuntisaak.defs.core.shared.Limits]). Matches `settings_base.clamp_story_pct` and `normalize_story_level`.
 */
@Serializable
class StoryLimits(
    /** Story lengths (about this many words) a request may name. */
    val lengths: List<Int>,
    /** Studied words a deck needs before a story can be graded against it. */
    val minKnownWords: Int,
    /** Studied words one prompt carries at most. */
    val maxPromptWords: Int,
    val maxParagraphs: Int,
    /** A bound on the new-word list, not a target. */
    val maxNewWords: Int,
    val maxOutputTokens: Int,
    val knownPctMin: Int,
    val knownPctMax: Int,
    val knownPctDefault: Int,
    val levels: List<String>,
    val levelDefault: String,
) {
    /** [value] truncated toward zero and forced into range; the default for anything not a number. */
    fun clampPercent(value: Double?): Int =
        value?.toInt()?.coerceIn(knownPctMin, knownPctMax) ?: knownPctDefault

    /** [level] when it is a known level (case-sensitive, untrimmed), else the default level. */
    fun normalizeLevel(level: String?): String = level?.takeIf { it in levels } ?: levelDefault
}
