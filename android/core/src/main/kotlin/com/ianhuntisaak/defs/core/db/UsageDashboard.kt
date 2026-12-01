package com.ianhuntisaak.defs.core.db

import kotlinx.serialization.Serializable
import kotlin.time.Duration
import kotlin.time.Duration.Companion.days
import kotlin.time.Duration.Companion.hours
import kotlin.time.Duration.Companion.minutes

/** A dashboard range: how far back it looks and how coarse its buckets are. Matches `usage._RANGES`. */
enum class UsageRange(val wire: String, val window: Duration, val bucket: Duration) {
    Hour("hour", 1.hours, 1.minutes),
    Day("day", 1.days, 1.hours),
    Week("week", 7.days, 6.hours),
    Month("month", 30.days, 1.days),
    ;

    companion object {
        fun fromWire(name: String): UsageRange? = entries.find { it.wire == name }
    }
}

/** Sums over every bucket of a range. */
@Serializable
data class UsageRangeTotals(
    val requestCount: Int,
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val cost: Double,
    val unpricedCount: Int,
)

/** `GET /api/usage/series` body; the client fills the empty buckets from [bucketMs]. */
@Serializable
data class UsageDashboard(
    val range: String,
    val bucketMs: Long,
    val windowMs: Long,
    val nowMs: Long,
    val series: List<UsageBucket>,
    val breakdown: List<UsageBreakdownRow>,
    val totals: UsageRangeTotals,
)

/** The usage of [range] up to now: buckets, per-model breakdown and totals. Matches `usage.usage_series`. */
suspend fun UsageLog.dashboard(range: UsageRange): UsageDashboard {
    val now = now()
    val since = now - range.window
    val series = series(range.bucket, since)
    return UsageDashboard(
        range = range.wire,
        bucketMs = range.bucket.inWholeMilliseconds,
        windowMs = range.window.inWholeMilliseconds,
        nowMs = now.toEpochMilliseconds(),
        series = series,
        breakdown = breakdown(since),
        totals = UsageRangeTotals(
            requestCount = series.sumOf { it.requestCount },
            inputTokens = series.sumOf { it.inputTokens },
            cachedInputTokens = series.sumOf { it.cachedInputTokens },
            outputTokens = series.sumOf { it.outputTokens },
            cost = series.sumOf { it.cost },
            unpricedCount = series.sumOf { it.unpricedCount },
        ),
    )
}
