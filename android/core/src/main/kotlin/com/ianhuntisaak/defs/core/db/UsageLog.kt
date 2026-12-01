package com.ianhuntisaak.defs.core.db

import com.ianhuntisaak.defs.core.cost.Meter
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.ZoneId
import kotlin.time.Clock
import kotlin.time.Duration
import kotlin.time.Instant

/**
 * One paid call to record. [cost] is null when the price is unknown; it is stored as unpriced
 * and never as a real $0.
 */
data class UsageEntry(
    val meter: Meter,
    val provider: String,
    val model: String,
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val cost: Double?,
)

/** A recorded paid call as the breaker seeds from it; [cost] is null for an unpriced call. */
data class RecentUsage(val meter: Meter, val createdAt: Instant, val cost: Double?)

/** Header totals (`GET /api/session/usage`); [cost] sums priced calls only. */
@Serializable
data class UsageTotals(
    @SerialName("totalInputTokens") val inputTokens: Long,
    @SerialName("totalCachedInputTokens") val cachedInputTokens: Long,
    @SerialName("totalOutputTokens") val outputTokens: Long,
    @SerialName("totalCost") val cost: Double,
    val requestCount: Int,
    val unpricedCount: Int,
)

@Serializable
data class UsageSummary(val today: UsageTotals, val lifetime: UsageTotals)

/** One non-empty time bucket of the dashboard series; [bucketStart] is epoch milliseconds. */
@Serializable
data class UsageBucket(
    val bucketStart: Long,
    val requestCount: Int,
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val cost: Double,
    val unpricedCount: Int,
)

/** Usage of one provider and model on one meter since a point in time. */
@Serializable
data class UsageBreakdownRow(
    val meter: Meter,
    val provider: String,
    val model: String,
    val requestCount: Int,
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val cost: Double,
    val unpricedCount: Int,
)

/**
 * The usage log (`usage_log`) and the breaker reset marker. Matches the usage functions of
 * `session.py`. Safe to share: calls go through [Database]'s lock. [zone] decides what "today"
 * means for [totals].
 */
class UsageLog(
    private val db: Database,
    private val clock: Clock,
    private val zone: ZoneId = ZoneId.systemDefault(),
) {
    /** Appends one row stamped with the current time. Only the gateway calls this, once per paid call. */
    suspend fun record(entry: UsageEntry) = db.write { conn ->
        conn.execute(
            """INSERT INTO usage_log
                   (inputTokens, cachedInputTokens, outputTokens, provider, model, cost, priced, meter, createdAt)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            entry.inputTokens, entry.cachedInputTokens, entry.outputTokens, entry.provider, entry.model,
            entry.cost ?: 0.0, if (entry.cost == null) 0 else 1, entry.meter.wire, nowMs(),
        )
    }

    /**
     * Paid calls within [window] of now, none from before the last [markBreakerReset]. One
     * indexed range scan. Matches `session.usage_for_breaker`.
     */
    suspend fun recentForBreaker(window: Duration): List<RecentUsage> = db.read { conn ->
        val since = maxOf(nowMs() - window.inWholeMilliseconds, conn.appMeta(BREAKER_RESET_KEY)?.toLongOrNull() ?: 0L)
        conn.query("SELECT meter, createdAt, cost, priced FROM usage_log WHERE createdAt >= ?", since) {
            RecentUsage(
                meter = Meter.fromWire(it.getText(0)),
                createdAt = Instant.fromEpochMilliseconds(it.getLong(1)),
                cost = it.getDouble(2).takeIf { _ -> it.getLong(3) != 0L },
            )
        }
    }

    /** Persists "the user reset the breaker now": older usage never reseeds it. */
    suspend fun markBreakerReset() = db.write { it.setAppMeta(BREAKER_RESET_KEY, nowMs().toString()) }

    /** Totals over every meter: since local midnight and since the last [clear]. */
    suspend fun totals(): UsageSummary = db.read { conn ->
        UsageSummary(today = conn.totalsSince(localMidnightMs()), lifetime = conn.totalsSince(0))
    }

    /** Usage in fixed [bucket]-sized time buckets since [since]; empty buckets are omitted. */
    suspend fun series(bucket: Duration, since: Instant): List<UsageBucket> {
        val bucketMs = bucket.inWholeMilliseconds
        require(bucketMs > 0) { "bucket must be at least one millisecond" }
        return db.read { conn ->
            conn.query(
                """SELECT (createdAt / ?) * ? AS bucketStart, $SUMS
                   FROM usage_log WHERE createdAt >= ? GROUP BY bucketStart ORDER BY bucketStart""",
                bucketMs, bucketMs, since.toEpochMilliseconds(),
            ) {
                UsageBucket(
                    bucketStart = it.getLong(0), requestCount = it.getLong(1).toInt(), inputTokens = it.getLong(2),
                    cachedInputTokens = it.getLong(3), outputTokens = it.getLong(4), cost = it.getDouble(5),
                    unpricedCount = it.getLong(6).toInt(),
                )
            }
        }
    }

    /** Per meter, provider and model usage since [since], most expensive first. */
    suspend fun breakdown(since: Instant): List<UsageBreakdownRow> = db.read { conn ->
        conn.query(
            """SELECT meter, provider, model, $SUMS
               FROM usage_log WHERE createdAt >= ? GROUP BY meter, provider, model ORDER BY SUM(cost) DESC""",
            since.toEpochMilliseconds(),
        ) {
            UsageBreakdownRow(
                meter = Meter.fromWire(it.getText(0)), provider = it.getText(1), model = it.getText(2),
                requestCount = it.getLong(3).toInt(), inputTokens = it.getLong(4), cachedInputTokens = it.getLong(5),
                outputTokens = it.getLong(6), cost = it.getDouble(7), unpricedCount = it.getLong(8).toInt(),
            )
        }
    }

    /** Deletes every usage row (the reset marker stays). */
    suspend fun clear() = db.write { it.execute("DELETE FROM usage_log") }

    /** The log's clock reading, so a dashboard and its window agree. */
    fun now(): Instant = clock.now()

    private fun nowMs(): Long = clock.now().toEpochMilliseconds()

    private fun localMidnightMs(): Long =
        java.time.Instant.ofEpochMilli(nowMs()).atZone(zone).toLocalDate().atStartOfDay(zone).toInstant().toEpochMilli()

    private companion object {
        const val BREAKER_RESET_KEY = "breakerResetMs"

        // Column order read by `series` and `breakdown`: count, input, cached, output, cost, unpriced.
        const val SUMS = """COUNT(*), COALESCE(SUM(inputTokens), 0), COALESCE(SUM(cachedInputTokens), 0),
            COALESCE(SUM(outputTokens), 0), COALESCE(SUM(cost), 0), COALESCE(SUM(1 - priced), 0)"""
    }
}

private fun androidx.sqlite.SQLiteConnection.totalsSince(sinceMs: Long): UsageTotals =
    queryOne(
        """SELECT COALESCE(SUM(inputTokens), 0), COALESCE(SUM(cachedInputTokens), 0),
                  COALESCE(SUM(outputTokens), 0), COALESCE(SUM(cost), 0), COUNT(*), COALESCE(SUM(1 - priced), 0)
           FROM usage_log WHERE createdAt >= ?""",
        sinceMs,
    ) {
        UsageTotals(
            inputTokens = it.getLong(0), cachedInputTokens = it.getLong(1), outputTokens = it.getLong(2),
            cost = it.getDouble(3), requestCount = it.getLong(4).toInt(), unpricedCount = it.getLong(5).toInt(),
        )
    } ?: error("aggregate query returned no row")
