package com.ianhuntisaak.defs.core.cost

import kotlin.time.Instant

/** Timestamped entries kept in time order. Not thread-safe: [AiCircuit] guards every use with its lock. */
internal class SlidingLog<T>(private val timeOf: (T) -> Instant) {
    private val entries = ArrayDeque<T>()

    fun add(entry: T) = entries.addLast(entry)

    /** Entries at or after [cutoff], oldest first. */
    fun since(cutoff: Instant): List<T> = entries.filter { timeOf(it) >= cutoff }

    fun countSince(cutoff: Instant): Int = entries.count { timeOf(it) >= cutoff }

    fun evictBefore(cutoff: Instant) = entries.removeAll { timeOf(it) < cutoff }

    /** Adds entries that may be older than the ones held, keeping time order. */
    fun merge(additions: List<T>) {
        val all = (entries + additions).sortedBy(timeOf)
        entries.clear()
        entries.addAll(all)
    }

    fun clear() = entries.clear()
}
