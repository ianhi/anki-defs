package com.ianhuntisaak.defs.core.language

import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import kotlin.test.Test
import kotlin.test.assertEquals

class LanguageResolverTest {
    private fun settings(deckLanguages: Map<String, String>, vararg codes: String) =
        LanguageSettings(codes.map { LanguageConfig(code = it) }, deckLanguages, activeLanguage = "")

    @Test
    fun `a deck's own root comes first, then the roots of the other decks of its language`() {
        val s = settings(
            mapOf("Spanish::Verbs" to "es", "Mexico" to "es", "Spanish" to "es", "Bangla" to "bn-IN"),
            "bn-IN",
        )
        assertEquals(listOf("Mexico", "Spanish"), s.languageRootDecks("Mexico::Slang"))
    }

    @Test
    fun `an unmapped deck takes the primary language`() {
        val s = settings(mapOf("Bangla" to "bn-IN"), "bn-IN")
        assertEquals(listOf("Other", "Bangla"), s.languageRootDecks("Other"))
    }
}
