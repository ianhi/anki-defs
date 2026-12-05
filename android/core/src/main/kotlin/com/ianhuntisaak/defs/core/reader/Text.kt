package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.serialName
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonEncoder
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement

// The Reader's wire models (`shared/types.ts`: Text, TextHead, TextPage, Recording, WordMark,
// TextSummary). A Text is the one saved thing behind pasted text, photos, PDFs and stories.

/** What a Text is; the rules for each kind are `shared/data/text-kinds.json`. */
@Serializable
enum class TextKind {
    @SerialName("notes") Notes,
    @SerialName("pdf") Pdf,
    @SerialName("story") Story,
    ;

    /** The wire name, which is also what the `kind` column holds. */
    val wire: String get() = serialName()

    companion object {
        fun fromWire(name: String): TextKind? = entries.find { it.wire == name }
    }
}

/** Where a page's content came from. */
@Serializable
enum class PageOrigin {
    @SerialName("paste") Paste,
    @SerialName("photo") Photo,
    @SerialName("pdf") Pdf,
    @SerialName("story") Story,
    ;

    val wire: String get() = serialName()

    companion object {
        fun fromWire(name: String): PageOrigin? = entries.find { it.wire == name }
    }
}

/** A word looked up or added to Anki in a Text. A mark only upgrades, in declaration order. */
@Serializable
enum class MarkState {
    @SerialName("lookedUp") LookedUp,
    @SerialName("added") Added,
    ;

    val wire: String get() = serialName()

    companion object {
        fun fromWire(name: String): MarkState? = entries.find { it.wire == name }
    }
}

/** Who made a recording; `tts` is AI speech made by the backend, never uploaded. */
@Serializable
enum class RecordingKind {
    @SerialName("self") Self,
    @SerialName("native") Native,
    @SerialName("upload") Upload,
    @SerialName("tts") Tts,
    ;

    val wire: String get() = serialName()

    companion object {
        fun fromWire(name: String): RecordingKind? = entries.find { it.wire == name }
    }
}

/** A generated story's CEFR level. */
@Serializable
enum class StoryLevel { A1, A2, B1, B2, C1, C2 }

/** A new word of a story with its gloss. */
@Serializable
data class StoryNewWord(val word: String, val gloss: String)

/** A story Text's generation options and its glossed new words (`Text.story`). */
@Serializable
data class StoryMeta(
    val lengthWords: Int,
    val targetKnownPct: Int,
    val level: StoryLevel,
    val topic: String? = null,
    val targetWords: List<String>? = null,
    val newWords: List<StoryNewWord>,
)

/** A PDF Text's file (`Text.pdf`). [hasFile]: the file is kept in the files directory. */
@Serializable
data class PdfMeta(
    val fileName: String,
    val fileHash: String,
    val textLayer: Boolean,
    val hasFile: Boolean,
)

/** The page's English; `sentences[i]` is translated as `translations[i]`. */
@Serializable
data class PageTranslation(val sentences: List<String>, val translations: List<String>)

/**
 * One page. [id] is stable (moves keep it; recordings point at it). [content] is null until
 * read (a photo or a scanned PDF page). [revision] goes up whenever the content changes.
 * [translation] is present only while it matches the current revision.
 */
@Serializable
data class TextPage(
    val id: String,
    val content: String?,
    val origin: PageOrigin,
    val revision: Int,
    val hasImage: Boolean,
    val translation: PageTranslation?,
)

@Serializable
data class WordMark(val surface: String, val state: MarkState)

/** One page a recording covers; [startMs] is where the page starts in the clip, if marked. */
@Serializable
data class RecordingSegment(val pageId: String, val pageRevision: Int, val startMs: Long?)

/** An audio clip of a Text, naming the pages it covers explicitly. */
@Serializable
data class Recording(
    val id: String,
    val kind: RecordingKind,
    val label: String,
    val mime: String,
    val durationMs: Long,
    val segments: List<RecordingSegment>,
    val createdAt: Long,
)

/**
 * A Text without its pages, marks and recordings. The kind's own fields ([titleTranslation],
 * [story], [pdf]) are left out of the JSON when absent, as the client expects.
 */
@Serializable
@OptIn(ExperimentalSerializationApi::class)
data class TextHead(
    val id: String,
    val language: String,
    val title: String,
    val kind: TextKind,
    val lastPageId: String?,
    val createdAt: Long,
    val updatedAt: Long,
    @EncodeDefault(EncodeDefault.Mode.NEVER) val titleTranslation: String? = null,
    @EncodeDefault(EncodeDefault.Mode.NEVER) val story: StoryMeta? = null,
    @EncodeDefault(EncodeDefault.Mode.NEVER) val pdf: PdfMeta? = null,
)

/**
 * The whole Text (`GET /api/reader/texts/{text_id}`). On the wire the head's fields sit beside
 * `pages`, `marks` and `recordings`, so it has its own serializer.
 */
@Serializable(with = TextSerializer::class)
data class Text(
    val head: TextHead,
    val pages: List<TextPage>,
    val marks: List<WordMark>,
    val recordings: List<Recording>,
)

/** A library row (`GET /api/reader/texts`). [readPages] counts pages with content. */
@Serializable
@OptIn(ExperimentalSerializationApi::class)
data class TextSummary(
    val id: String,
    val language: String,
    val title: String,
    val kind: TextKind,
    val pageCount: Int,
    val readPages: Int,
    val recordingCount: Int,
    @EncodeDefault(EncodeDefault.Mode.NEVER) val level: StoryLevel? = null,
    val createdAt: Long,
    val updatedAt: Long,
)

internal object TextSerializer : KSerializer<Text> {
    override val descriptor: SerialDescriptor = JsonObject.serializer().descriptor

    override fun serialize(encoder: Encoder, value: Text) {
        val json = (encoder as JsonEncoder).json
        val head = json.encodeToJsonElement(value.head) as JsonObject
        encoder.encodeJsonElement(
            buildJsonObject {
                head.forEach { (key, element) -> put(key, element) }
                put("pages", json.encodeToJsonElement(value.pages))
                put("marks", json.encodeToJsonElement(value.marks))
                put("recordings", json.encodeToJsonElement(value.recordings))
            },
        )
    }

    override fun deserialize(decoder: Decoder): Text {
        val json = (decoder as JsonDecoder).json
        val fields = decoder.decodeJsonElement() as JsonObject
        return Text(
            head = json.decodeFromJsonElement(fields),
            pages = json.decodeFromJsonElement(fields.getValue("pages")),
            marks = json.decodeFromJsonElement(fields.getValue("marks")),
            recordings = json.decodeFromJsonElement(fields.getValue("recordings")),
        )
    }
}
