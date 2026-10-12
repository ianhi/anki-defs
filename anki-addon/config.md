## anki-defs Add-on Settings

Add-on-specific settings only. All other settings (OpenRouter API key, text and
vision models, deck, TTS keys, etc.) are configured through the web UI at
`http://localhost:<port>` after starting the add-on.

- **port**: HTTP server port (default: 28735)

On first start after the OpenRouter-only change, the add-on removes the obsolete
`aiProvider`, `geminiApiKey`, `claudeApiKey` and `geminiModel` settings (the old
Gemini key is kept as the Google Cloud TTS key `ttsGoogleApiKey`). Beforehand it
copies the add-on config and `user_files/session.db` to
`user_files/backups/pre-openrouter-<timestamp>/`; restore with
`scripts/restore-settings-backup.py --config-dir <addon>/user_files`.
