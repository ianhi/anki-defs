package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.db.StorageError
import kotlinx.coroutines.flow.FlowCollector

/**
 * Runs the paid part of a stream, ending it with one `error` event when the provider fails, the
 * key is missing or storage fails; what was emitted before stays. A breaker trip is none of these:
 * it propagates to `respondEventStream`, which reports it as `circuit_open`.
 */
internal suspend inline fun FlowCollector<ServerEvent>.reportingFailures(block: () -> Unit) {
    try {
        block()
    } catch (e: AiRequestException) {
        emit(ServerEvent.Error(e.userMessage()))
    } catch (e: MissingApiKeyError) {
        emit(ServerEvent.Error(e.message.orEmpty()))
    } catch (e: StorageError) {
        emit(ServerEvent.Error(e.message.orEmpty()))
    }
}
