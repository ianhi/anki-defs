"""Input-size caps for single-call AI routes (one place, so none is forgotten).

Bottle accepts up to ``MEMFILE_MAX`` (20 MB) per request, and every byte of a text field
ends up in a paid prompt. Each cap is generous for real use (a long article, a whole
chapter section, a phone photo) and a request over it is a 400 with :func:`too_large`'s
message, before any AI call. Multi-call routes are bounded separately by work plans.
Documented in ``DOCS/api-contract.md`` ("Input limits").
"""

from __future__ import annotations

MAX_CHAT_MESSAGE_CHARS = 20_000  # POST /api/chat/stream newMessage
MAX_TRANSLATE_CHARS = 40_000  # POST /api/translate/passage: passage + all sentences together
MAX_TEMPLATE_CHARS = 50_000  # POST /api/anki/merge-templates: each of current / proposed
MAX_IMAGE_BASE64_CHARS = 14_000_000  # photo uploads, base64 of the file (~10 MB image)
MAX_TRANSCRIPTION_CHARS = 20_000  # POST /api/photo/cloze-extract transcription
MAX_PDF_SCOUT_JSON_CHARS = 400_000  # POST /api/pdf/scout: the sections as JSON
MAX_PDF_SCOUT_SECTIONS = 500  # POST /api/pdf/scout
MAX_PDF_EXTRACT_CHARS = 100_000  # POST /api/pdf/extract: primary text, and supporting text
MAX_SHORTEN_SENTENCE_CHARS = 2_000  # POST /api/chat/shorten sentence
MAX_SHORTEN_NOTE_CHARS = 300  # POST /api/chat/shorten note (and previous)
MAX_STORY_TOPIC_CHARS = 200  # POST /api/reader/story topic
MAX_STORY_TARGET_WORDS = 10  # POST /api/reader/story targetWords (count)
MAX_STORY_TARGET_WORD_CHARS = 60  # POST /api/reader/story, each target word
MAX_DECK_NAME_CHARS = 200  # POST /api/reader/story deck
MAX_LANGUAGE_CODE_CHARS = 32  # POST /api/reader/texts language
MAX_PDF_FILE_BYTES = 15_000_000  # POST /api/reader/texts: a PDF kept on the server
MAX_TEXT_PAGES = 2_000  # POST /api/reader/texts: pages of one PDF
MAX_TEXT_PAGE_CHARS = 100_000  # one page's content (create, edit)
MAX_TEXT_TITLE_CHARS = 200  # a Text's title
MAX_NAME_SURFACE_CHARS = 100  # PUT /api/reader/names surface
MAX_PAGE_IMAGE_BYTES = 10_000_000  # one page photo (create, add pages, retake)
MAX_PAGES_PER_ADD = 30  # POST /api/reader/texts (photos) and .../pages: pages per request
MAX_READ_JOB_PAGES = 50  # POST .../read: pages one job reads (one vision call each)
MAX_MARK_SURFACE_CHARS = 100  # PUT .../marks surface
MAX_RECORDING_BYTES = 60_000_000  # POST .../recordings audio file
MAX_RECORDING_LABEL_CHARS = 80  # a recording's label
# POST /api/anki/comprehensibility: unique passage words. Most are free (studied, deck or
# cached); the paid lookups are bounded separately by lemma_index.lemmatize (chunks, plan).
MAX_COMPREHENSIBILITY_FORMS = 5_000


def too_large(what: str, size: int, limit: int, unit: str = "characters") -> dict[str, str]:
    """The 400 body for an over-limit input (the caller sets ``response.status = 400``)."""
    return {"error": f"{what} is too large ({size:,} {unit}; the limit is {limit:,})"}
