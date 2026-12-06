package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.cost.AiCircuit
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue
import kotlin.time.Duration.Companion.seconds

@OptIn(ExperimentalCoroutinesApi::class)
class SseTest {
    private val limits = StreamLimits(maxSeconds = 600, heartbeatSeconds = 10)
    private val done = ServerEvent.Done().frame()

    @Test
    fun anIdleStreamWritesAHeartbeatEveryTenSecondsAndNeverRestartsItsWork() = runTest {
        var started = 0
        val slowCall: Flow<ServerEvent> = flow {
            started++
            delay(25.seconds)
            emit(ServerEvent.Done())
        }
        val frames = slowCall.toFrames(limits).toList()
        assertEquals(listOf(HEARTBEAT_FRAME, HEARTBEAT_FRAME, done), frames)
        assertEquals(1, started, "the heartbeat must not repeat the events' work")
        assertEquals(25_000, currentTime)
    }

    @Test
    fun aStreamPastItsLifetimeIsCancelledAndEndsWithAnError() = runTest {
        var cancelled = false
        val stuck: Flow<ServerEvent> = flow {
            try {
                awaitCancellation()
            } finally {
                cancelled = true
            }
        }
        val frames = stuck.toFrames(limits).toList()
        assertEquals(ServerEvent.Error("stream timeout").frame(), frames.last())
        assertTrue(frames.dropLast(1).all { it == HEARTBEAT_FRAME })
        assertTrue(cancelled, "the stream's work must be cancelled, not left running")
        assertEquals(600_000, currentTime)
    }

    @Test
    fun aBreakerTripEndsTheStreamWithACircuitOpenEvent() = runTest {
        val circuit = AiCircuit(com.ianhuntisaak.defs.core.cost.realLimits(), 0.0, com.ianhuntisaak.defs.core.cost.FakeClock())
        val tripped: Flow<ServerEvent> = flow {
            repeat(1000) { circuit.recordAndCheck(com.ianhuntisaak.defs.core.cost.Meter.Ai) }
        }
        val host = JobEvents()
        val frames = tripped.toFrames(limits).trackJob(host.tracker).toList()
        assertTrue(frames.single().startsWith("data: {\"type\":\"circuit_open\",\"data\":{"), frames.toString())
        assertEquals(0, host.tracker.activeCount)
        assertEquals(1 to 1, host.starts to host.stops)
    }

    @Test
    fun aNormalStreamLeavesItsJob() = runTest {
        val host = JobEvents()
        val frames = flowOf(ServerEvent.Done()).toFrames(limits).trackJob(host.tracker).toList()
        assertEquals(listOf(done), frames)
        assertEquals(0, host.tracker.activeCount)
        assertEquals(1 to 1, host.starts to host.stops)
    }

    @Test
    fun aThrowingStreamLeavesItsJob() = runTest {
        val host = JobEvents()
        val broken = flow<ServerEvent> {
            emit(ServerEvent.Done())
            throw IllegalStateException("stream failed")
        }
        assertFailsWith<IllegalStateException> { broken.toFrames(limits).trackJob(host.tracker).toList() }
        assertEquals(0, host.tracker.activeCount)
        assertEquals(1 to 1, host.starts to host.stops)
    }

    @Test
    fun aClientCancellationLeavesItsJob() = runTest {
        val host = JobEvents()
        val firstFrame = CompletableDeferred<Unit>()
        val response = launch {
            flow {
                emit(ServerEvent.Done())
                awaitCancellation()
            }.toFrames(limits).trackJob(host.tracker).collect { firstFrame.complete(Unit) }
        }
        firstFrame.await()
        assertEquals(1, host.tracker.activeCount)
        response.cancelAndJoin()
        assertEquals(0, host.tracker.activeCount)
        assertEquals(1 to 1, host.starts to host.stops)
    }

    @Test
    fun overlappingStreamsProduceOneStartAndOneStop() = runTest {
        val host = JobEvents()
        val bothCollecting = CompletableDeferred<Unit>()
        var frames = 0
        fun collectStream() = launch {
            flow {
                emit(ServerEvent.Done())
                awaitCancellation()
            }.toFrames(limits).trackJob(host.tracker).collect {
                frames += 1
                if (frames == 2) bothCollecting.complete(Unit)
            }
        }
        val first = collectStream()
        val second = collectStream()
        bothCollecting.await()
        assertEquals(2, host.tracker.activeCount)
        assertEquals(1 to 0, host.starts to host.stops)
        first.cancelAndJoin()
        assertEquals(1, host.tracker.activeCount)
        assertEquals(0, host.stops)
        second.cancelAndJoin()
        assertEquals(0, host.tracker.activeCount)
        assertEquals(1 to 1, host.starts to host.stops)
    }

    private class JobEvents : ActiveJobs.Listener {
        var starts = 0
        var stops = 0
        val tracker = ActiveJobs(this)

        override fun onFirstJobStarted() {
            starts += 1
        }

        override fun onLastJobEnded() {
            stops += 1
        }
    }
}
