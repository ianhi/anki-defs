package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.transcribePage
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.db.TextsStore
import com.ianhuntisaak.defs.core.db.UnreadImagePage
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import java.nio.file.NoSuchFileException
import java.util.Base64
import java.util.concurrent.ConcurrentHashMap

/** The unread photo pages of one Text a read job reads, in reading order. */
class ReadJob(val textId: String, val language: LanguageDefinition, val pages: List<UnreadImagePage>)

/**
 * The paid read job of a Text: one vision call per unread photo page, in order, under one declared
 * work plan, streaming `usage` and `page_read` and ending with `done`. Matches `routes/texts.read_pages`.
 *
 * One instance serves every request: it remembers the pages a running job is reading, so a page
 * another job already reads is skipped and never paid for twice. A job is admitted whole by its plan
 * or refused before the first call, makes one call per page and never retries; a page counts only
 * if it still has the photo that was read when the answer lands (the store checks). An error stops
 * the job, pages already read stay saved, and a vanished client cancels the flow before the next call.
 */
class PageReading(
    private val texts: TextsStore,
    private val ai: Ai,
    private val prompts: PromptBuilder,
    private val circuit: AiCircuit,
    private val titleChars: Int,
) {
    private val reading: MutableSet<String> = ConcurrentHashMap.newKeySet()

    /** The events of [job]; cold, so each collection is one run. */
    fun events(job: ReadJob): Flow<ServerEvent> = flow {
        val mine = job.pages.filter { reading.add(it.pageId) }
        try {
            if (mine.isNotEmpty()) {
                val prompt = prompts.readerTranscribe(job.language)
                // Declared up front: admitted whole or refused before any call.
                circuit.workPlan(mine.size, "Reading pages") { plan ->
                    for (page in mine) {
                        // Retaken or deleted since the job began: nothing spent.
                        val photo = try {
                            texts.readFile(page.image)
                        } catch (_: NoSuchFileException) {
                            continue
                        }
                        val image = ImageInput(Base64.getEncoder().encodeToString(photo), page.image.type.mime)
                        val read = ai.transcribePage(prompt, image, plan, titleChars)
                        emit(ServerEvent.Usage(TokenUsage.of(read.usage)))
                        if (read.text.trimSpace().isNotEmpty()) {
                            texts.saveReadContent(job.textId, page.pageId, page.image, read.text.trimSpace(), read.title)
                        }
                        // Null: the page was deleted while it was read.
                        texts.page(job.textId, page.pageId)?.let { emit(ServerEvent.PageRead(it)) }
                    }
                }
            }
            emit(ServerEvent.Done())
        } catch (e: AiRequestException) {
            emit(ServerEvent.Error(e.userMessage()))
        } catch (e: MissingApiKeyError) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        } catch (e: StorageError) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        } finally {
            reading.removeAll(mine.map { it.pageId }.toSet())
        }
    }
}
