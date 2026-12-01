-- Session database: cards, pending queue, word cache, lemma cache, usage log.
-- Run by both backends on every open; every statement is idempotent. The columns added to
-- older databases by Python-only migrations are part of these definitions, in the order a
-- migrated database ends up with them.

CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    word TEXT NOT NULL,
    definition TEXT NOT NULL,
    nativeDefinition TEXT NOT NULL DEFAULT '',
    exampleSentence TEXT NOT NULL DEFAULT '',
    sentenceTranslation TEXT NOT NULL DEFAULT '',
    createdAt INTEGER NOT NULL,
    noteId INTEGER NOT NULL,
    deckName TEXT NOT NULL,
    modelName TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending (
    id TEXT PRIMARY KEY,
    word TEXT NOT NULL,
    definition TEXT NOT NULL,
    nativeDefinition TEXT NOT NULL DEFAULT '',
    exampleSentence TEXT NOT NULL DEFAULT '',
    sentenceTranslation TEXT NOT NULL DEFAULT '',
    createdAt INTEGER NOT NULL,
    deckName TEXT NOT NULL,
    modelName TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cards_word ON cards(word);
CREATE INDEX IF NOT EXISTS idx_cards_definition ON cards(definition);
CREATE INDEX IF NOT EXISTS idx_cards_sentence_trans ON cards(sentenceTranslation);
CREATE INDEX IF NOT EXISTS idx_cards_native_def ON cards(nativeDefinition);

CREATE TABLE IF NOT EXISTS word_cache (
    word TEXT NOT NULL,
    deck TEXT NOT NULL,
    PRIMARY KEY (word, deck)
);

CREATE TABLE IF NOT EXISTS language_lemmas (
    language TEXT NOT NULL,
    surface TEXT NOT NULL,
    lemma TEXT NOT NULL,
    PRIMARY KEY (language, surface)
);

CREATE TABLE IF NOT EXISTS language_names (
    language TEXT NOT NULL,
    surface TEXT NOT NULL,
    PRIMARY KEY (language, surface)
);

-- priced: 0 = cost unknown, never a real $0. meter: 'ai' completions vs 'tts' synthesis.
-- cachedInputTokens: the part of inputTokens served from the provider's prompt cache.
CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inputTokens INTEGER NOT NULL,
    outputTokens INTEGER NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    cost REAL NOT NULL DEFAULT 0,
    createdAt INTEGER NOT NULL,
    priced INTEGER NOT NULL DEFAULT 1,
    meter TEXT NOT NULL DEFAULT 'ai',
    cachedInputTokens INTEGER NOT NULL DEFAULT 0
);

-- The breaker reseeds from the last hour of usage at startup (one range scan).
CREATE INDEX IF NOT EXISTS idx_usage_created ON usage_log(createdAt);

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
