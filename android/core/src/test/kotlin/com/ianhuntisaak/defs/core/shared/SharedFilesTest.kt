package com.ianhuntisaak.defs.core.shared

import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue

class SharedFilesTest {
    private val assets = DirectoryAssetSource(File(System.getProperty("defs.repoRoot")))
    private val shared = SharedFiles.load(assets)

    /** The repo's files with the given paths replaced by text, or removed when null. */
    private fun assetsWith(replace: Map<String, String?>) = object : AssetSource by assets {
        override fun read(path: String): ByteArray? =
            if (path in replace) replace[path]?.encodeToByteArray() else assets.read(path)
    }

    @Test
    fun everyPromptFileHasAKey() {
        val known = PromptKey.entries.map { it.file }.toSet() + PROMPT_VARIABLES_FILE
        assertEquals(assets.list("shared/prompts").toSet(), known, "a prompt file without a PromptKey, or a key without a file")
    }

    @Test
    fun everyDataFileIsParsedHereOrExposedRaw() {
        // android-host.json is read by the Android host (MainActivity) and the client, not the backend.
        val known = DataFile.entries.map { it.file }.toSet() + setOf("models.json", "limits.json", "android-host.json")
        assertEquals(assets.list("shared/data").toSet(), known)
    }

    @Test
    fun languagesAreKeyedByCodeAndFallBackToTheBaseCode() {
        assertEquals(assets.list("shared/languages").size, shared.languages.size)
        assertEquals("kmr", shared.fileLanguage("kmr")?.code)
        assertEquals("kmr", shared.fileLanguage("kmr-TR")?.code)
        assertNull(shared.fileLanguage("xx-YY"))
        assertTrue(shared.fileLanguage("es-MX")?.isLatinScript == true)
        assertTrue(shared.fileLanguage("bn-IN")?.isLatinScript == false)
    }

    @Test
    fun storyLevelsKeepFileOrder() {
        assertEquals(listOf("A1", "A2", "B1"), shared.prompt(PromptKey.GradedStory).levels.keys.take(3))
    }

    @Test
    fun aMissingFileFailsLoudlyNamingIt() {
        val e = assertFailsWith<SharedDataException> {
            SharedFiles.load(assetsWith(mapOf("shared/prompts/sentence.json" to null)))
        }
        assertTrue("shared/prompts/sentence.json" in e.message.orEmpty())
    }

    @Test
    fun aMalformedFileFailsLoudlyNamingIt() {
        val e = assertFailsWith<SharedDataException> {
            SharedFiles.load(assetsWith(mapOf("shared/languages/kmr.json" to """{"code": "kmr"}""")))
        }
        assertTrue("shared/languages/kmr.json" in e.message.orEmpty())
    }
}
