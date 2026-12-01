package com.ianhuntisaak.defs.core.db

import androidx.sqlite.SQLiteConnection

// `app_meta` holds small string facts about the app's own state. Its only key today is the
// breaker reset marker, owned by `UsageLog`, so there is no public repository.

internal fun SQLiteConnection.appMeta(key: String): String? =
    queryOne("SELECT value FROM app_meta WHERE key = ?", key) { it.getText(0) }

internal fun SQLiteConnection.setAppMeta(key: String, value: String) =
    execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)", key, value)
