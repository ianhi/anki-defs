package com.ianhuntisaak.defs.core.cost

import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlin.math.round
import kotlin.time.Clock
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds
import kotlin.time.Instant

/**
 * The global circuit breaker for outbound paid calls. Every paid provider call goes through the
 * gateway, which calls [recordAndCheck] before the network request. Matches `ai_circuit`.
 *
 * Each [Meter] has its own sliding windows (short, medium, and a long one that latches until
 * [reset]). Deliberate bulk work declares a [Plan] first: [declarePlan] admits the whole plan
 * against its own allowance or refuses it before any call. Calls carrying the plan handle skip the
 * storm windows; calls without it are storm-metered as usual, a call carrying a plan whose calls are all used is
 * refused ([AiCircuitTripped.PlanExhausted]: the plan is a ceiling for its job), and the long
 * window counts plan calls too, so it stays the ceiling over everything.
 *
 * Thread-safe: one lock guards all state, so a check and its recording are atomic.
 * [clock] is read under that lock; windows are measured on it.
 */
class AiCircuit(
    limits: AiBreakerLimits,
    /** The registry's highest TTS price per character; sizes the character budget and prices seeded TTS rows. */
    private val maxTtsPricePerChar: Double,
    private val clock: Clock,
) {
    private val lock = ReentrantLock()
    private val planWindow = limits.planWindow.toWindow()
    private val charWindow = limits.ttsCharWindow
    private val refusalVisible = limits.refusalVisible
    private val ai = MeterState(limits.aiWindows.map(WindowSpec::toWindow), charLimit = null)
    private val tts = MeterState(
        limits.ttsWindows.map(WindowSpec::toWindow),
        charLimit = (limits.ttsCharBudgetUsd / maxTtsPricePerChar).toInt(),
    )
    private var seeded = false

    private class OpenTrip(val trip: AiCircuitTripped.WindowExceeded, val until: Instant?) {
        fun isActiveAt(now: Instant) = until == null || now < until
    }

    private class Refusal(val trip: AiCircuitTripped.PlanRefused, val visibleUntil: Instant)

    private class CharUse(val at: Instant, val count: Int)

    /** The sliding-window state of one meter. */
    private class MeterState(val windows: List<Window>, val charLimit: Int?) {
        init {
            require(windows.isNotEmpty()) { "a meter needs at least one window" }
        }

        /** The longest window, last by construction; it latches and counts plan calls. */
        val ceiling = windows.last()
        val horizon = windows.maxOf { it.span }
        val calls = SlidingLog<Instant> { it }
        val planCalls = SlidingLog<Instant> { it }
        val chars = SlidingLog<CharUse> { it.at }
        var plans = emptyList<Plan>()
        var open: OpenTrip? = null
        var refusal: Refusal? = null
        var tripCount = 0

        fun trip(trip: AiCircuitTripped.WindowExceeded, now: Instant): AiCircuitTripped.WindowExceeded {
            val until = when (val cooldown = trip.cooldown) {
                Cooldown.UntilReset -> null
                is Cooldown.For -> now + cooldown.duration
            }
            open = OpenTrip(trip, until)
            tripCount++
            return trip
        }

        fun clear() {
            calls.clear()
            planCalls.clear()
            chars.clear()
            plans = emptyList()
            refusal = null
            open = null
        }
    }

    private fun state(meter: Meter) = when (meter) {
        Meter.Ai -> ai
        Meter.Tts -> tts
    }

    /** True until [seed] has run since the start or the last [reset]. */
    val needsSeed: Boolean get() = lock.withLock { !seeded }

    /**
     * Seeds the hourly windows from persisted usage so a restart keeps the latch. Each row counts
     * toward its meter's long window only (never the storm windows); TTS rows also count toward the
     * character budget at their cost over the maximum price per character. Only the first call after
     * a start or [reset] has an effect. Does not itself trip: the next call over a limit does.
     * Matches `ai_circuit.seed`.
     */
    fun seed(rows: List<SeedRow>) {
        lock.withLock {
            if (!seeded) seedLocked(rows)
        }
    }

    private fun seedLocked(rows: List<SeedRow>) {
        val now = clock.now()
        for (meter in Meter.entries) {
            val state = state(meter)
            val own = rows.filter { it.meter == meter }
            state.planCalls.merge(own.map { now - it.age })
            if (state.charLimit != null) {
                // Python's round() is half to even, as kotlin.math.round.
                state.chars.merge(own.map { CharUse(now - it.age, round(it.costUsd / maxTtsPricePerChar).toInt()) })
            }
        }
        seeded = true
    }

    /**
     * Accounts for one outbound paid call and throws [AiCircuitTripped.WindowExceeded] when the
     * breaker is open or this call crosses a limit. A blocked call is not recorded. [plan] attributes
     * an AI call to a declared plan while it is live: it is then checked against the long
     * window only; a plan with no calls left throws [AiCircuitTripped.PlanExhausted] before anything is recorded. [units] is the call's size in characters (TTS), checked against the character budget.
     * Matches `ai_circuit.record_and_check`.
     */
    fun recordAndCheck(meter: Meter, plan: Plan? = null, units: Int = 0) {
        require(units >= 0) { "units must not be negative" }
        lock.withLock {
            val state = state(meter)
            val now = clock.now()
            if (plan != null && meter == Meter.Ai && plan.used >= plan.declared) {
                throw AiCircuitTripped.PlanExhausted(plan.label, plan.declared)
            }
            state.open?.let { open ->
                if (open.isActiveAt(now)) throw open.trip
                // The cooldown ended: close the breaker but keep the history, so the hourly latch can accumulate.
                state.open = null
            }
            state.evict(now)

            val coveringPlan = plan?.takeIf { meter == Meter.Ai && it.remaining(now) > 0 }
            for (window in if (coveringPlan != null) listOf(state.ceiling) else state.windows) {
                val cutoff = now - window.span
                var count = state.calls.countSince(cutoff) + 1
                if (window == state.ceiling) count += state.planCalls.countSince(cutoff)
                if (count > window.limit) {
                    throw state.trip(
                        AiCircuitTripped.WindowExceeded(window.name, TripUnit.Calls, count, window.limit, window.span, window.cooldown),
                        now,
                    )
                }
            }

            if (state.charLimit != null && units > 0) {
                val total = state.chars.since(now - charWindow).sumOf { it.count } + units
                if (total > state.charLimit) {
                    throw state.trip(
                        AiCircuitTripped.WindowExceeded(
                            TTS_CHARS_WINDOW, TripUnit.Characters, total, state.charLimit, charWindow, Cooldown.UntilReset,
                        ),
                        now,
                    )
                }
                state.chars.add(CharUse(now, units))
            }

            if (coveringPlan != null) {
                coveringPlan.used++
                state.planCalls.add(now)
            } else {
                state.calls.add(now)
            }
        }
    }

    /**
     * Admits a bulk job of [calls] paid calls, or throws [AiCircuitTripped.PlanRefused]. All or
     * nothing, before any paid call: the plan must fit the plan allowance and what is left under the
     * hourly ceiling, counting what other live plans reserved. An open breaker refuses too. Close the
     * plan (or use [workPlan]) to release what it did not use. Matches `ai_circuit.declare_plan`.
     */
    fun declarePlan(calls: Int, label: String): Plan = lock.withLock {
        val state = ai
        val now = clock.now()
        state.open?.takeIf { it.isActiveAt(now) }?.let { throw it.trip }
        state.evict(now)
        state.plans = state.plans.filter { it.remaining(now) > 0 }
        val reserved = state.plans.sumOf { it.remaining(now) }

        val inPlan = state.planCalls.since(now - planWindow.span)
        val planFree = planWindow.limit - inPlan.size - reserved
        val ceilingCutoff = now - state.ceiling.span
        val ceilingFree = state.ceiling.limit -
            state.calls.countSince(ceilingCutoff) - state.planCalls.countSince(ceilingCutoff) - reserved

        if (calls > minOf(planFree, ceilingFree)) {
            val planBinds = planFree <= ceilingFree
            val binding = if (planBinds) planWindow else state.ceiling
            val free = maxOf(0, if (planBinds) planFree else ceilingFree)
            val stamps = if (planBinds) inPlan else (state.calls.since(now - binding.span) + state.planCalls.since(now - binding.span)).sorted()
            val refusal = AiCircuitTripped.PlanRefused(
                label, requested = calls, available = free, limit = binding.limit, span = binding.span,
                wait = waitForRoom(missing = calls - free, calls, binding, stamps, now),
                window = if (planBinds) planWindow.name else state.ceiling.name,
            )
            state.refusal = Refusal(refusal, now + refusalVisible)
            throw refusal
        }

        Plan(label, calls, expiresAt = now + planWindow.span).also { state.plans = state.plans + it }
    }

    /** How long until [missing] calls age out of [window], or null when waiting cannot make room. */
    private fun waitForRoom(missing: Int, requested: Int, window: Window, stamps: List<Instant>, now: Instant): Duration? =
        if (requested <= window.limit && missing in 1..stamps.size) {
            maxOf(1.seconds, stamps[missing - 1] + window.span - now)
        } else {
            null
        }

    /** Releases a plan's unused reservation; calling it again does nothing. */
    fun closePlan(plan: Plan) = lock.withLock { plan.closed = true }

    /** Declares a plan for the duration of [block] and closes it afterwards, also when [block] throws. */
    inline fun <T> workPlan(calls: Int, label: String, block: (Plan) -> T): T {
        val plan = declarePlan(calls, label)
        try {
            return block(plan)
        } finally {
            closePlan(plan)
        }
    }

    /** A snapshot for the UI: the AI meter's open/latched state and windows, the plan allowance, the TTS limits. */
    fun status(): BreakerStatus = lock.withLock {
        val now = clock.now()
        val open = ai.open?.takeIf { it.isActiveAt(now) }
        val ceiling = ai.ceiling
        BreakerStatus(
            open = open != null,
            latched = open != null && open.until == null,
            retryAfter = open?.until?.let { maxOf(Duration.ZERO, it - now).toSeconds() },
            reason = open?.trip?.message,
            notice = open?.trip?.notice,
            tripCount = ai.tripCount,
            windows = ai.windows.map { window ->
                val cutoff = now - window.span
                val plansCounted = if (window == ceiling) ai.planCalls.countSince(cutoff) else 0
                BreakerStatus.WindowStatus(window.name, window.span.toSeconds(), window.limit, ai.calls.countSince(cutoff) + plansCounted)
            },
            plan = BreakerStatus.PlanStatus(
                seconds = planWindow.span.toSeconds(),
                limit = planWindow.limit,
                used = ai.planCalls.countSince(now - planWindow.span),
                reserved = ai.plans.sumOf { it.remaining(now) },
            ),
            refusal = ai.refusal?.takeIf { now < it.visibleUntil }?.trip?.notice,
            ttsWindows = tts.windows.map { BreakerStatus.WindowLimit(it.name, it.span.toSeconds(), it.limit) },
            ttsChars = BreakerStatus.CharBudgetStatus(
                seconds = charWindow.toSeconds(),
                limit = checkNotNull(tts.charLimit),
                used = tts.chars.since(now - charWindow).sumOf { it.count },
            ),
        )
    }

    /** Clears every meter's history, plans and trips, and closes the breakers (manual recovery). The trip count is cumulative and stays. */
    fun reset() = lock.withLock {
        ai.clear()
        tts.clear()
        seeded = false
    }

    private fun MeterState.evict(now: Instant) {
        calls.evictBefore(now - horizon)
        chars.evictBefore(now - charWindow)
        planCalls.evictBefore(now - maxOf(horizon, planWindow.span))
    }

    private companion object {
        const val TTS_CHARS_WINDOW = "tts_chars"
    }
}
