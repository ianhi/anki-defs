package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.settings.SecretField
import com.ianhuntisaak.defs.core.settings.SecretStore
import java.security.SecureRandom
import java.util.Base64

/**
 * The secret every request under `/api` must present: the app's WebView sends it as the
 * [COOKIE_NAME] cookie, a tool as `Authorization: Bearer`. Never empty.
 *
 * [toString] hides the value so a log line or an exception message cannot leak it.
 */
@JvmInline
value class ApiToken(val value: String) {
    init {
        require(value.isNotEmpty()) { "an API token is never empty" }
    }

    override fun toString() = "ApiToken(…)"

    companion object {
        const val COOKIE_NAME = "anki_defs_token"
        private const val BYTES = 32

        /**
         * The token kept in [secrets], created on first run. Call once at startup, before the
         * server accepts requests. Matches `api_token.get_token`.
         */
        fun loadOrCreate(secrets: SecretStore, random: SecureRandom = SecureRandom()): ApiToken {
            secrets.read(SecretField.ApiToken)?.takeIf { it.isNotEmpty() }?.let { return ApiToken(it) }
            val bytes = ByteArray(BYTES).also(random::nextBytes)
            val token = ApiToken(Base64.getUrlEncoder().withoutPadding().encodeToString(bytes))
            secrets.write(SecretField.ApiToken, token.value)
            return token
        }
    }
}
