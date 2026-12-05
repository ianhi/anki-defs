package com.ianhuntisaak.defs.core.db

import com.ianhuntisaak.defs.core.cost.Meter
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import kotlinx.coroutines.test.runTest
import java.io.File
import java.time.ZoneOffset
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlin.time.Clock
import kotlin.time.Duration.Companion.hours
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Instant

private class MutableClock(var instant: Instant) : Clock {
    override fun now(): Instant = instant
}

private suspend fun withDb(block: suspend (Database) -> Unit) {
    val root = File(System.getProperty("defs.sharedDir")).parentFile
    Database.open(":memory:", DirectoryAssetSource(root), JvmDriverErrors).use { block(it) }
}

class SessionCardsTest {
    @Test
    fun promoteMovesPendingToCardsAtomically() = runTest {
        withDb { db ->
            val cards = SessionCards(db)
            cards.addPending(pending("a"))
            assertNull(cards.promote("missing", 1))
            val card = cards.promote("a", noteId = 77)
            assertEquals(77, card?.noteId)
            val state = cards.state()
            assertEquals(listOf(card), state.cards)
            assertTrue(state.pendingQueue.isEmpty())
            assertFalse(cards.removePending("a"))
            assertTrue(cards.remove("a"))
        }
    }

    @Test
    fun historySearchMatchesAnyTextFieldNewestFirst() = runTest {
        withDb { db ->
            val cards = SessionCards(db)
            cards.add(pending("1", createdAt = 1).promote(1).copy(word = "apple"))
            cards.add(pending("2", createdAt = 2).promote(2).copy(word = "pear", sentenceTranslation = "an apple a day"))
            cards.add(pending("3", createdAt = 3).promote(3).copy(word = "plum"))
            val page = cards.searchHistory("  apple ")
            assertEquals(listOf("2", "1"), page.items.map { it.id })
            assertEquals(2, page.total)
            assertEquals(listOf("2"), cards.searchHistory(null, limit = 1, offset = 1).items.map { it.id })
            assertEquals(3, cards.searchHistory("  ").total)
            cards.clearAll()
            assertEquals(0, cards.searchHistory(null).total)
        }
    }
}

class CachesTest {
    @Test
    fun wordCacheRoundTripsAndReplacesADeck() = runTest {
        withDb { db ->
            val store = WordCacheStore(db)
            store.add("A", "x")
            store.replaceDeck("B", setOf("y", "z"))
            assertEquals(mapOf("A" to setOf("x"), "B" to setOf("y", "z")), store.load())
            store.replaceDeck("B", setOf("y"))
            assertEquals(setOf("y"), store.load().getValue("B"))
        }
    }

    @Test
    fun lemmasAndNamesAreKeptPerLanguage() = runTest {
        withDb { db ->
            val lexicon = LanguageLexicon(db)
            lexicon.addLemmas("bn", mapOf("a" to "b"))
            lexicon.addLemmas("bn", mapOf("a" to "c"))
            lexicon.addLemmas("es", mapOf("a" to "d"))
            assertEquals(mapOf("a" to "c"), lexicon.lemmas("bn"))
            assertEquals(mapOf("a" to "d"), lexicon.lemmas("es"))
            lexicon.addNames("bn", listOf("n1", "n2"))
            lexicon.addNames("bn", listOf("n1"))
            lexicon.removeName("bn", "n2")
            assertEquals(setOf("n1"), lexicon.names("bn"))
        }
    }
}

class UsageLogTest {
    private val t0 = Instant.fromEpochMilliseconds(1_700_000_000_000)

    private fun entry(cost: Double?, meter: Meter = Meter.Ai, model: String = "m") =
        UsageEntry(meter, "p", model, inputTokens = 10, cachedInputTokens = 4, outputTokens = 5, cost = cost)

    @Test
    fun anUnknownPriceIsUnpricedNeverZeroDollars() = runTest {
        withDb { db ->
            val log = UsageLog(db, MutableClock(t0))
            log.record(entry(null))
            log.record(entry(0.5))
            assertEquals(listOf(null, 0.5), log.recentForBreaker(1.hours).map { it.cost })
            val totals = log.totals().lifetime
            assertEquals(2, totals.requestCount)
            assertEquals(1, totals.unpricedCount)
            assertEquals(0.5, totals.cost)
            assertEquals(8, totals.cachedInputTokens)
        }
    }

    @Test
    fun todayStartsAtLocalMidnight() = runTest {
        withDb { db ->
            val clock = MutableClock(t0)
            val log = UsageLog(db, clock, ZoneOffset.UTC)
            val midnight = Instant.fromEpochMilliseconds(t0.toEpochMilliseconds() / 86_400_000 * 86_400_000)
            clock.instant = midnight - 1.minutes
            log.record(entry(1.0))
            clock.instant = midnight + 1.minutes
            log.record(entry(2.0))
            val totals = log.totals()
            assertEquals(2.0, totals.today.cost)
            assertEquals(3.0, totals.lifetime.cost)
        }
    }

    @Test
    fun seriesBucketsAndBreakdownRanksByCost() = runTest {
        withDb { db ->
            val clock = MutableClock(Instant.fromEpochMilliseconds(0) + 1.hours)
            val log = UsageLog(db, clock)
            log.record(entry(1.0, model = "cheap"))
            clock.instant += 5.minutes
            log.record(entry(3.0, model = "dear"))
            log.record(entry(null, Meter.Tts, model = "voice"))
            clock.instant += 3.hours
            log.record(entry(1.0, model = "cheap"))

            val series = log.series(1.hours, Instant.fromEpochMilliseconds(0))
            assertEquals(listOf(3_600_000L, 14_400_000L), series.map { it.bucketStart })
            assertEquals(listOf(3, 1), series.map { it.requestCount })
            assertEquals(1, series[0].unpricedCount)
            assertEquals(4.0, series[0].cost)

            val breakdown = log.breakdown(Instant.fromEpochMilliseconds(0))
            assertEquals(listOf("dear", "cheap", "voice"), breakdown.map { it.model })
            assertEquals(2, breakdown[1].requestCount)
            assertEquals(Meter.Tts, breakdown[2].meter)
        }
    }

    @Test
    fun breakerSeedIgnoresUsageBeforeTheResetMarker() = runTest {
        withDb { db ->
            val clock = MutableClock(t0)
            val log = UsageLog(db, clock)
            log.record(entry(1.0))
            clock.instant += 10.minutes
            log.markBreakerReset()
            clock.instant += 10.minutes
            log.record(entry(2.0))
            assertEquals(listOf(2.0), log.recentForBreaker(1.hours).map { it.cost })
            assertEquals(1, log.recentForBreaker(15.minutes).size)
            log.clear()
            assertEquals(0, log.totals().lifetime.requestCount)
            assertEquals(emptyList(), log.recentForBreaker(1.hours))
        }
    }
}
