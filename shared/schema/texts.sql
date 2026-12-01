-- Reader texts: a Text, its pages, word marks and recordings. Run by both backends on every
-- open; every statement is idempotent. Python-only migrations convert older layouts first.

CREATE TABLE IF NOT EXISTS texts (
    id TEXT PRIMARY KEY,
    language TEXT NOT NULL,
    title TEXT NOT NULL,
    titleAuto INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    lastPageId TEXT,
    createdAt INTEGER NOT NULL,
    updatedAt INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_texts_updated ON texts(updatedAt);

CREATE TABLE IF NOT EXISTS text_pages (
    id TEXT PRIMARY KEY,
    textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
    ord REAL NOT NULL,
    content TEXT,
    origin TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    imageHash TEXT,
    imageMime TEXT,
    titleHint TEXT,
    translation TEXT,
    createdAt INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_text_pages_text ON text_pages(textId, ord);
CREATE INDEX IF NOT EXISTS idx_text_pages_image ON text_pages(imageHash);

CREATE TABLE IF NOT EXISTS text_marks (
    textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
    surface TEXT NOT NULL,
    state TEXT NOT NULL,
    updatedAt INTEGER NOT NULL,
    PRIMARY KEY (textId, surface)
);

CREATE TABLE IF NOT EXISTS text_recordings (
    id TEXT PRIMARY KEY,
    textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    mime TEXT NOT NULL,
    durationMs INTEGER NOT NULL,
    fileHash TEXT NOT NULL,
    createdAt INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_text_recordings_text ON text_recordings(textId);
CREATE INDEX IF NOT EXISTS idx_text_recordings_file ON text_recordings(fileHash);

CREATE TABLE IF NOT EXISTS text_recording_segments (
    recordingId TEXT NOT NULL REFERENCES text_recordings(id) ON DELETE CASCADE,
    pageId TEXT NOT NULL REFERENCES text_pages(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    pageRevision INTEGER NOT NULL,
    startMs INTEGER,
    PRIMARY KEY (recordingId, pageId)
);
CREATE INDEX IF NOT EXISTS idx_text_segments_page ON text_recording_segments(pageId);
