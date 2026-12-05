package com.ianhuntisaak.defs.core.settings

import kotlinx.serialization.Serializable

/**
 * The graded reader's settings limits, the `story` section of `shared/data/limits.json`
 * (parse it with [parse]). Matches `settings_base.clamp_story_pct` and `normalize_story_level`.
 */
@Serializable
class StoryLimits(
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

    @Serializable
    private class File(val story: StoryLimits)

    companion object {
        /** Parses `shared/data/limits.json`. */
        fun parse(json: String): StoryLimits = settingsJson.decodeFromString<File>(json).story
    }
}
