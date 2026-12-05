package com.ianhuntisaak.defs.core.cost

import kotlin.time.Instant

/**
 * A declared bulk job: the handle [AiCircuit.declarePlan] returns and every covered paid call
 * carries. Its counters change only under the circuit's lock.
 */
class Plan internal constructor(val label: String, val declared: Int, internal val expiresAt: Instant) {
    internal var used = 0
    internal var closed = false

    /** Calls still covered: 0 once used up, closed or expired. */
    internal fun remaining(now: Instant): Int = if (closed || now >= expiresAt) 0 else declared - used
}

/**
 * Calls to declare for a job expected to make [calls]: plus 20% (at least 1) for JSON-heal retries.
 * The padding is the job's whole allowance for repairs: the plan is a ceiling, and a job whose
 * replies need more stops with [AiCircuitTripped.PlanExhausted]. Matches `ai_circuit.padded`.
 */
fun padded(calls: Int): Int = calls + maxOf(1, calls / 5)
