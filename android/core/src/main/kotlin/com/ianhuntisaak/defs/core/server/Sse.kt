package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.shared.ModelCapabilityError
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.response.header
import io.ktor.server.response.respondBytesWriter
import io.ktor.server.response.respondText
import io.ktor.utils.io.writeStringUtf8
import kotlinx.coroutines.channels.ProducerScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.Serializable
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

/**
 * How long a stream may stay open and how often it writes a heartbeat; the `stream` section of
 * `shared/data/limits.json`. Matches `_helpers.STREAM_MAX_SECONDS` and `STREAM_HEARTBEAT_SECONDS`.
 */
@Serializable
class StreamLimits(val maxSeconds: Int, val heartbeatSeconds: Int) {
    val maxLifetime: Duration get() = maxSeconds.seconds
    val heartbeat: Duration get() = heartbeatSeconds.seconds
}

/** An SSE comment line; clients ignore it, but writing it makes a closed connection fail the write. */
internal const val HEARTBEAT_FRAME = ": ping\n\n"

/**
 * Answers with [events] as a server-sent event stream. Matches `_helpers.sse_stream`.
 *
 * The events run in the response's own coroutine, so a client that goes away cancels them: the
 * gateway checks for cancellation before every paid call, so an aborted stream stops spending,
 * while a call already started finishes and is recorded. The heartbeat makes a vanished client
 * show up within [StreamLimits.heartbeat], also while a slow call is running.
 */
suspend fun ApplicationCall.respondEventStream(limits: StreamLimits, events: Flow<ServerEvent>) {
    response.header(HttpHeaders.CacheControl, "no-cache")
    respondBytesWriter(ContentType.Text.EventStream) {
        events.toFrames(limits).trackJob(application.attributes[JobTrackerKey]).collect { frame ->
            writeStringUtf8(frame)
            flush()
        }
    }
}

/** Enters one host job for this collection, including when its writer fails or is canceled. */
internal fun <T> Flow<T>.trackJob(jobs: JobTracker): Flow<T> = flow {
    jobs.enter()
    try {
        collect { emit(it) }
    } finally {
        jobs.exit()
    }
}

/**
 * Answers a request an SSE route refuses before any work: [status] and one `error` event, served
 * as an event stream like the route's other answers. Matches `_helpers.sse_refusal`.
 */
suspend fun ApplicationCall.respondSseRefusal(status: HttpStatusCode, message: String) {
    respondText(ServerEvent.Error(message).frame(), ContentType.Text.EventStream, status)
}

/**
 * The frames of a stream: every event of [this], then nothing more.
 *
 * - **A breaker trip ends the stream with a `circuit_open` event**, and a model that cannot do
 *   what the request needs with an `error` event. This is the stream's only report of a trip
 *   (the other is the 429 handler in `WebApp.kt`), so route code never catches one.
 * - **A heartbeat frame every [StreamLimits.heartbeat]**, written by its own coroutine that
 *   touches nothing but the output: it cannot start, repeat or delay the events' work.
 * - **After [StreamLimits.maxLifetime] the events are cancelled** (a started paid call finishes
 *   and is recorded, then nothing more is called) and an `error` event ends the stream.
 *
 * Collecting [this] happens once; nothing here ever collects it again.
 */
internal fun Flow<ServerEvent>.toFrames(limits: StreamLimits): Flow<String> = channelFlow {
    val events = launch { sendEvents(this@toFrames) }
    val heartbeat = launch {
        while (true) {
            delay(limits.heartbeat)
            send(HEARTBEAT_FRAME)
        }
    }
    val finished = withTimeoutOrNull(limits.maxLifetime) { events.join() } != null
    heartbeat.cancel()
    if (!finished) {
        events.cancel()
        send(ServerEvent.Error("stream timeout").frame())
    }
}

/** Sends the frame of each event of [events], with the breaker and capability refusals as events. */
private suspend fun ProducerScope<String>.sendEvents(events: Flow<ServerEvent>) {
    try {
        events.collect { send(it.frame()) }
    } catch (tripped: AiCircuitTripped) {
        send(ServerEvent.CircuitOpen(tripped.notice).frame())
    } catch (refused: ModelCapabilityError) {
        send(ServerEvent.Error(refused.message).frame())
    }
}
