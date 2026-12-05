package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.reader.ReaderLimits
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.text.booleanOrNull
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.tooLarge
import com.ianhuntisaak.defs.core.text.trimSpace
import io.ktor.server.routing.Route
import io.ktor.server.routing.put
import kotlinx.serialization.Serializable
import com.ianhuntisaak.defs.core.text.codePointLength

/** The answer of `PUT /api/reader/names`: the surface as stored (trimmed) and whether it is a name now. */
@Serializable
private class NameBody(val surface: String, val isName: Boolean)

/**
 * Words the learner marks as "not a word to learn" (a name, a place), per language. Free: it only
 * writes the language's name list. Matches `routes/names.py`.
 */
fun Route.nameRoutes(backend: Backend) {
    val limits = ReaderLimits.of(backend.shared.limits)

    put("/api/reader/names") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val deck = body["deck"].stringOrNull()?.takeIf { it.trimSpace().isNotEmpty() } ?: throw ClientError(400, "deck is required")
        val surface = body["surface"].stringOrNull()?.takeIf { it.trimSpace().isNotEmpty() } ?: throw ClientError(400, "surface is required")
        val isName = body["isName"].booleanOrNull() ?: throw ClientError(400, "isName must be true or false")
        if (deck.codePointLength() > limits.deckNameChars) throw tooLarge("deck name", deck.codePointLength(), limits.deckNameChars)
        if (surface.codePointLength() > limits.nameSurfaceChars) throw tooLarge("word", surface.codePointLength(), limits.nameSurfaceChars)

        val language = backend.languages.forDeck(deck.trimSpace(), backend.settings.settings().languageSettings)
        val trimmed = surface.trimSpace()
        val key = normalizeWord(trimmed)
        if (key.isNotEmpty()) {
            if (isName) backend.lexicon.addNames(language.code, listOf(key)) else backend.lexicon.removeName(language.code, key)
        }
        call.respondJson(NameBody(trimmed, isName))
    }
}
