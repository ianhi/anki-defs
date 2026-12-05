package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.reader.ReaderLimits
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.server.booleanOrNull
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.server.stringOrNull
import com.ianhuntisaak.defs.core.server.tooLarge
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.text.PyStr
import io.ktor.server.routing.Route
import io.ktor.server.routing.put
import kotlinx.serialization.Serializable

/** The answer of `PUT /api/reader/names`: the surface as stored (trimmed) and whether it is a name now. */
@Serializable
private class NameBody(val surface: String, val isName: Boolean)

/**
 * Words the learner marks as "not a word to learn" (a name, a place), per language. Free: it only
 * writes the language's name list. Matches `routes/names.py`.
 */
fun Route.nameRoutes(backend: Backend) {
    val limits = ReaderLimits.parse(backend.shared.data(DataFile.Limits))

    put("/api/reader/names") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val deck = body["deck"].stringOrNull()?.takeIf { PyStr.strip(it).isNotEmpty() } ?: throw ClientError(400, "deck is required")
        val surface = body["surface"].stringOrNull()?.takeIf { PyStr.strip(it).isNotEmpty() } ?: throw ClientError(400, "surface is required")
        val isName = body["isName"].booleanOrNull() ?: throw ClientError(400, "isName must be true or false")
        if (deck.pyLength() > limits.deckNameChars) throw tooLarge("deck name", deck.pyLength(), limits.deckNameChars)
        if (surface.pyLength() > limits.nameSurfaceChars) throw tooLarge("word", surface.pyLength(), limits.nameSurfaceChars)

        val language = backend.languages.forDeck(PyStr.strip(deck), backend.settings.settings().languageSettings)
        val trimmed = PyStr.strip(surface)
        val key = normalizeWord(trimmed)
        if (key.isNotEmpty()) {
            if (isName) backend.lexicon.addNames(language.code, listOf(key)) else backend.lexicon.removeName(language.code, key)
        }
        call.respondJson(NameBody(trimmed, isName))
    }
}
