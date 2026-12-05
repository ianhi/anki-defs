"""Input-size caps for single-call AI routes (one place, so none is forgotten).

Bottle accepts up to ``MEMFILE_MAX`` (20 MB) per request, and every byte of a text field
ends up in a paid prompt. Each cap is generous for real use (a long article, a whole
chapter section, a phone photo) and a request over it is a 400 with :func:`too_large`'s
message, before any AI call. Multi-call routes are bounded separately by work plans.
Documented in ``DOCS/api-contract.md`` ("Input limits").
"""

from __future__ import annotations

from ..limits import INPUT, READER

# Values live in shared/data/limits.json ("input", and "reader", which the client also reads).

MAX_CHAT_MESSAGE_CHARS = INPUT["chatMessageChars"]  # POST /api/chat/stream newMessage
# POST /api/translate/passage: passage + all sentences together
MAX_TRANSLATE_CHARS = INPUT["translateChars"]
MAX_TRANSLATE_SENTENCES = INPUT["translateSentences"]  # POST /api/translate/passage sentences
# POST /api/anki/merge-templates: each of current / proposed
MAX_TEMPLATE_CHARS = INPUT["templateChars"]
MAX_PHOTO_BYTES = INPUT["photoBytes"]  # every photo upload (photo cards, Reader pages, retakes)
MAX_TRANSCRIPTION_CHARS = INPUT["transcriptionChars"]  # POST /api/photo/cloze-extract transcription
MAX_PDF_SCOUT_JSON_CHARS = INPUT["pdfScoutJsonChars"]  # POST /api/pdf/scout: the sections as JSON
MAX_PDF_SCOUT_SECTIONS = INPUT["pdfScoutSections"]  # POST /api/pdf/scout
# POST /api/pdf/extract: primary text, and supporting text
MAX_PDF_EXTRACT_CHARS = INPUT["pdfExtractChars"]
MAX_SHORTEN_SENTENCE_CHARS = INPUT["shortenSentenceChars"]  # POST /api/chat/shorten sentence
MAX_SHORTEN_NOTE_CHARS = INPUT["shortenNoteChars"]  # POST /api/chat/shorten note (and previous)
MAX_STORY_TOPIC_CHARS = INPUT["storyTopicChars"]  # POST /api/reader/story topic
MAX_STORY_TARGET_WORDS = INPUT["storyTargetWords"]  # POST /api/reader/story targetWords (count)
# POST /api/reader/story, each target word
MAX_STORY_TARGET_WORD_CHARS = INPUT["storyTargetWordChars"]
MAX_DECK_NAME_CHARS = INPUT["deckNameChars"]  # POST /api/reader/story deck
MAX_LANGUAGE_CODE_CHARS = INPUT["languageCodeChars"]  # POST /api/reader/texts language
MAX_PDF_FILE_BYTES = INPUT["pdfFileBytes"]  # POST /api/reader/texts: a PDF kept on the server
MAX_TEXT_PAGES = INPUT["textPages"]  # POST /api/reader/texts: pages of one PDF
MAX_TEXT_PAGE_CHARS = INPUT["textPageChars"]  # one page's content (create, edit)
MAX_TEXT_TITLE_CHARS = INPUT["textTitleChars"]  # a Text's title
MAX_NAME_SURFACE_CHARS = INPUT["nameSurfaceChars"]  # PUT /api/reader/names surface
MAX_PAGES_PER_ADD: int = READER["pagesPerAddMax"]  # photos or pages per add request
MAX_READ_JOB_PAGES: int = READER["readJobMaxPages"]  # POST .../read: one vision call each
MAX_MARK_SURFACE_CHARS = INPUT["markSurfaceChars"]  # PUT .../marks surface
MAX_RECORDING_BYTES = INPUT["recordingBytes"]  # POST .../recordings audio file
MAX_RECORDING_LABEL_CHARS: int = READER["recordingLabelMaxChars"]
# POST /api/anki/comprehensibility: unique passage words. Most are free (studied, deck or
# cached); the paid lookups are bounded separately by lemma_index.lemmatize (chunks, plan).
MAX_COMPREHENSIBILITY_FORMS = INPUT["comprehensibilityForms"]


def too_large(what: str, size: int, limit: int, unit: str = "characters") -> dict[str, str]:
    """The 400 body for an over-limit input (the caller sets ``response.status = 400``)."""
    return {"error": f"{what} is too large ({size:,} {unit}; the limit is {limit:,})"}
