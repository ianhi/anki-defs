package com.ianhuntisaak.defs.core.shared

import com.ianhuntisaak.defs.core.cost.AiBreakerLimits
import com.ianhuntisaak.defs.core.reader.ReaderSection
import com.ianhuntisaak.defs.core.server.StreamLimits
import com.ianhuntisaak.defs.core.settings.StoryLimits
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

/**
 * `shared/data/limits.json` as one typed value, parsed once at startup ([SharedFiles.limits]); the
 * Python backend reads the same file through `services/limits.py`. Each section goes to the code
 * that needs it.
 */
@Serializable
class Limits(
    val aiBreaker: AiBreakerLimits,
    val ai: AiLimits,
    val chat: ChatLimits,
    val wordCache: WordCacheLimits,
    val lemmaIndex: LemmaIndexLimits,
    val session: SessionLimits,
    val stream: StreamLimits,
    val input: InputLimits,
    val reader: ReaderSection,
    val story: StoryLimits,
    val pdf: PdfLimits,
    val photo: PhotoLimits,
    val tts: TtsLimits,
) {
    companion object {
        private val json = Json { ignoreUnknownKeys = true }

        /** Parses the text of `limits.json`; malformed content is an `IllegalArgumentException`. */
        fun parse(text: String): Limits = json.decodeFromString(text)
    }
}

/** The provider calls' defaults, timeouts and live-price refresh intervals (the `ai` section). */
@Serializable
class AiLimits(
    val defaultTextMaxTokens: Int,
    val defaultVisionMaxTokens: Int,
    val pricesMaxAgeSeconds: Int,
    val pricesRetryAfterSeconds: Int,
    val textTimeoutSeconds: Int,
    val visionTimeoutSeconds: Int,
    val modelListTimeoutSeconds: Int,
) {
    val pricesMaxAge: Duration get() = pricesMaxAgeSeconds.seconds
    val pricesRetryAfter: Duration get() = pricesRetryAfterSeconds.seconds
}

/** The chat route's classification and fan-out limits (the `chat` section). */
@Serializable
class ChatLimits(
    /** A message of this many code points or more, or with a space, is a sentence rather than a word. */
    val singleWordChars: Int,
    val maxParallelLookups: Int,
)

/** How long a deck's word set counts as fresh (the `wordCache` section). */
@Serializable
class WordCacheLimits(val refreshTtlSeconds: Int) {
    val refreshTtl: Duration get() = refreshTtlSeconds.seconds
}

/**
 * How lemmatize calls are batched and how long a deck whose index build failed waits before the
 * next automatic attempt (the `lemmaIndex` section).
 */
@Serializable
class LemmaIndexLimits(
    /** Surfaces sent in one lemmatize call. */
    val chunkSurfaces: Int,
    val failureBackoffSeconds: Int,
) {
    val failureBackoff: Duration get() = failureBackoffSeconds.seconds
}

/** Page size bounds of the session history route (the `session` section). */
@Serializable
class SessionLimits(val historyDefaultLimit: Int, val historyMaxLimit: Int)

/** The input caps of the routes that take user text or files (the `input` section); each is a 400 before any AI call. */
@Serializable
class InputLimits(
    val chatMessageChars: Int,
    val shortenSentenceChars: Int,
    val shortenNoteChars: Int,
    val languageCodeChars: Int,
    val deckNameChars: Int,
    val nameSurfaceChars: Int,
    val markSurfaceChars: Int,
    val textTitleChars: Int,
    val textPageChars: Int,
    val textPages: Int,
    /** Sections one PDF scout request takes. */
    val pdfScoutSections: Int,
    /** Characters of the sections' JSON outline one PDF scout request takes. */
    val pdfScoutJsonChars: Int,
    /** Characters of each text block (primary, supporting) one PDF extract takes. */
    val pdfExtractChars: Int,
    val translateChars: Int,
    /** Characters of each template (current, proposed) one merge-templates request takes. */
    val templateChars: Int,
    /** Sentences one translate-passage request takes. */
    val translateSentences: Int,
    val photoBytes: Long,
    val pdfFileBytes: Long,
    val recordingBytes: Long,
    /** Passage forms one comprehensibility check takes. */
    val comprehensibilityForms: Int,
    /** Code points of a graded story's topic. */
    val storyTopicChars: Int,
    /** Required words one story request takes. */
    val storyTargetWords: Int,
    val storyTargetWordChars: Int,
    /** Characters of the transcription one cloze extract takes. */
    val transcriptionChars: Int,
)

/** What one clip may be and how much of them the disk cache keeps (the `tts` section). */
@Serializable
class TtsLimits(
    /** Longest text, in code points, one clip may carry; a story's paragraphs are cut to it. */
    val maxSpeakChars: Int,
    val cacheMaxBytes: Long,
)

/** How PDF extraction is batched and what the scout may answer with (the `pdf` section). */
@Serializable
class PdfLimits(
    /** Lines (vocab pairs or glossary entries) per card call: the card prompts truncate beyond about a dozen words. */
    val batchLines: Int,
    val scoutMinOutputTokens: Int,
    /** Output tokens the scout is given per section, above the minimum. */
    val scoutOutputTokensPerSection: Int,
)

/** Photo handling (the `photo` section). */
@Serializable
class PhotoLimits(
    /** Pairs per card call. */
    val generateChunkSize: Int,
    /** The longest side, in pixels, a photo is downscaled to on the device before upload. */
    val maxSide: Int,
)

