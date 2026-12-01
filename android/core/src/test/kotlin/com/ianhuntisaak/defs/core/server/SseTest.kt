package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.cost.AiCircuit
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import kotlin.time.Duration.Companion.seconds

@OptIn(ExperimentalCoroutinesApi::class)
class SseTest {
    private val limits = StreamLimits(maxLifetime = 600.seconds, heartbeat = 10.seconds)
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
        val frames = tripped.toFrames(limits).toList()
        assertTrue(frames.single().startsWith("data: {\"type\":\"circuit_open\",\"data\":{"), frames.toString())
    }
}
