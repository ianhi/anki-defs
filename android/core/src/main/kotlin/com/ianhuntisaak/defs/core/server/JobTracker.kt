package com.ianhuntisaak.defs.core.server

import io.ktor.util.AttributeKey

/** The host's view of stream jobs; tests and other hosts may supply [None]. */
interface JobTracker {
    fun enter()

    fun exit()

    object None : JobTracker {
        override fun enter() = Unit

        override fun exit() = Unit
    }
}

internal val JobTrackerKey = AttributeKey<JobTracker>("DefsJobTracker")

/** Counts concurrent jobs and notifies the host only when the set becomes nonempty or empty. */
class ActiveJobs(private val listener: Listener) : JobTracker {
    interface Listener {
        fun onFirstJobStarted()

        fun onLastJobEnded()
    }

    private var count = 0

    val activeCount: Int
        @Synchronized get() = count

    @Synchronized
    override fun enter() {
        count += 1
        if (count == 1) listener.onFirstJobStarted()
    }

    @Synchronized
    override fun exit() {
        check(count > 0) { "No active stream job to leave" }
        count -= 1
        if (count == 0) listener.onLastJobEnded()
    }
}
