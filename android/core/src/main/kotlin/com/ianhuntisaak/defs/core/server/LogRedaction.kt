package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.text.PY_SPACE
import com.ianhuntisaak.defs.core.text.PY_SPACE_CHARS
import com.ianhuntisaak.defs.core.text.pyRegex

private val SECRETS = listOf(
    // A query parameter that carries a key or token; the value ends at `&`, a quote or whitespace.
    pyRegex("""(?i)([?&](?:key|api_key|token|access_token)=)[^&"'$PY_SPACE_CHARS]+"""),
    // An `Authorization: Bearer` header's token.
    pyRegex("""(?i)(authorization:$PY_SPACE*bearer$PY_SPACE+)[^$PY_SPACE_CHARS]+"""),
)

/**
 * [text] with keys and tokens replaced by `<redacted>`: query parameters such as `?key=` and
 * `Authorization: Bearer` headers. For any log line that interpolates text the app did not write
 * (an exception's message can carry a request URL). Matches `log_redaction.redact`.
 */
fun redactSecrets(text: String): String = SECRETS.fold(text) { acc, pattern -> pattern.replace(acc, "\$1<redacted>") }
