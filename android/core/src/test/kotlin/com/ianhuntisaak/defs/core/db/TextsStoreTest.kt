package com.ianhuntisaak.defs.core.db

import com.ianhuntisaak.defs.core.reader.MarkState
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.RecordingKind
import com.ianhuntisaak.defs.core.reader.TextKind
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import kotlinx.coroutines.test.runTest
import java.io.File
import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.exists
import kotlin.io.path.listDirectoryEntries
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlin.time.Clock
import kotlin.time.Instant

private class StepClock : Clock {
    private var millis = 1_000L
    override fun now(): Instant = Instant.fromEpochMilliseconds(millis++)
}

private fun jpeg(seed: Int) = Upload(byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), seed.toByte()), FileType.Jpeg)
private fun audio(seed: Int) = Upload(byteArrayOf('O'.code.toByte(), 'g'.code.toByte(), 'g'.code.toByte(), 'S'.code.toByte(), seed.toByte()), FileType.Ogg)

private class World(val store: TextsStore, val db: Database, val filesDir: Path) {
    fun storedFiles(): Set<String> = if (filesDir.exists()) filesDir.listDirectoryEntries().map { it.fileName.toString() }.toSet() else emptySet()
    fun file(upload: Upload) = FileRef(fileHash(upload.bytes), upload.type).fileName
}

private suspend fun withStore(block: suspend World.() -> Unit) {
    val root = File(System.getProperty("defs.sharedDir")).parentFile
    val dir = Files.createTempDirectory("texts-store")
    try {
        Database.open(":memory:", DirectoryAssetSource(root)).use { db ->
            val filesDir = dir.resolve("files")
            World(TextsStore(db, TextFiles(filesDir), StepClock()), db, filesDir).block()
        }
    } finally {
        dir.toFile().deleteRecursively()
    }
}

private fun notes(title: String = "t", auto: Boolean = false) = NewText("bn", title, TextKind.Notes, titleAuto = auto)
private fun paste(content: String) = NewPage(content, PageOrigin.Paste)
private fun photo(upload: Upload) = NewPage(null, PageOrigin.Photo, upload)

class TextsStoreFilesTest {
    @Test
    fun aFailedWriteLeavesNoOrphanFileAndNoRow() = runTest {
        withStore {
            val text = store.createText(notes(), listOf(paste("a")))
            // The segment names a page that is not in the Text, after the audio file is saved.
            assertFailsWith<UnknownPage> {
                store.addRecording(text.head.id, RecordingKind.Upload, "x", audio(1), 10, listOf(SegmentDraft("nope")))
            }
            assertTrue(storedFiles().isEmpty())
            assertTrue(store.text(text.head.id)!!.recordings.isEmpty())

            assertFailsWith<UnknownPage> { store.addPages(text.head.id, listOf(photo(jpeg(1))), Placement.After("nope")) }
            assertTrue(storedFiles().isEmpty())
            assertEquals(1, store.pageCount(text.head.id))
        }
    }

    @Test
    fun aNewTextWhoseLaterRowFailsLeavesNoFileAndNoText() = runTest {
        withStore {
            // Both pages get the id "page": the second insert fails after both photos are saved.
            val ids = listOf("text", "page", "page").iterator()
            val clashing = TextsStore(db, TextFiles(filesDir), StepClock()) { ids.next() }
            assertFailsWith<androidx.sqlite.SQLiteException> {
                clashing.createText(notes(), listOf(photo(jpeg(1)), photo(jpeg(2))))
            }
            assertTrue(storedFiles().isEmpty())
            assertTrue(store.texts().isEmpty())
        }
    }

    @Test
    fun deletingAPageKeepsAPhotoAnotherTextStillNames() = runTest {
        withStore {
            val shared = jpeg(1)
            val a = store.createText(notes("a"), listOf(photo(shared), paste("x")))
            val b = store.createText(notes("b"), listOf(photo(shared)))
            assertEquals(setOf(file(shared)), storedFiles())

            assertTrue(store.deletePage(a.head.id, a.pages[0].id))
            assertEquals(setOf(file(shared)), storedFiles())

            assertTrue(store.deleteText(b.head.id))
            assertEquals(emptySet(), storedFiles())
        }
    }

    @Test
    fun deletingATextRemovesItsPhotosPdfAndRecordingsButNotSharedFiles() = runTest {
        withStore {
            val shared = jpeg(1)
            val own = jpeg(2)
            val clip = audio(3)
            val a = store.createText(notes("a"), listOf(photo(shared), photo(own)))
            store.addRecording(a.head.id, RecordingKind.Self, "r", clip, 5, listOf(SegmentDraft(a.pages[0].id)))
            val b = store.createText(notes("b"), listOf(photo(shared)))
            val pdf = Upload("%PDF-1".toByteArray(), FileType.Pdf)
            val c = store.openPdfText("bn", "doc", NewPdf("doc.pdf", true, pdf), listOf("p1"))
            assertEquals(4, storedFiles().size)

            store.deleteText(a.head.id)
            assertEquals(setOf(file(shared), file(pdf)), storedFiles())
            store.deleteText(c.head.id)
            assertEquals(setOf(file(shared)), storedFiles())
            assertEquals(1, store.text(b.head.id)!!.pages.size)
        }
    }

    @Test
    fun aRetakeReleasesTheOldPhotoUnlessSharedAndUnreadsThePage() = runTest {
        withStore {
            val old = jpeg(1)
            val a = store.createText(notes(), listOf(photo(old)))
            val pageId = a.pages[0].id
            assertTrue(store.saveReadContent(a.head.id, pageId, FileRef(fileHash(old.bytes), old.type), "text", null))
            val retaken = store.setPageImage(a.head.id, pageId, jpeg(2), clearContent = true)!!
            assertNull(retaken.content)
            assertEquals(3, retaken.revision)
            assertEquals(setOf(file(jpeg(2))), storedFiles())
            // The read that started on the old photo cannot land on the retaken one.
            assertFalse(store.saveReadContent(a.head.id, pageId, FileRef(fileHash(old.bytes), old.type), "stale", null))
            assertNull(store.page(a.head.id, pageId)!!.content)
        }
    }

    @Test
    fun unreferencedFilesAreSweptButReferencedOnesStay() = runTest {
        withStore {
            val kept = jpeg(1)
            store.createText(notes(), listOf(photo(kept)))
            Files.write(filesDir.resolve("a".repeat(64) + ".jpg"), byteArrayOf(1))
            Files.write(filesDir.resolve("left.tmp"), byteArrayOf(1))
            store.removeUnreferencedFiles()
            assertEquals(setOf(file(kept)), storedFiles())
        }
    }

    @Test
    fun sniffersTellTypesByTheirFirstBytes() {
        assertEquals(FileType.Pdf, sniffPdf("%PDF-1.7".toByteArray()))
        assertNull(sniffPdf("hello".toByteArray()))
        assertEquals(FileType.Jpeg, sniffImage(jpeg(0).bytes))
        assertEquals(FileType.Png, sniffImage(byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)))
        assertEquals(FileType.Webp, sniffImage("RIFF....WEBP".toByteArray()))
        assertNull(sniffImage("RIFF....WAVE".toByteArray()))
        assertEquals(FileType.Wav, sniffAudio("RIFF....WAVE".toByteArray()))
        assertEquals(FileType.Mp4Audio, sniffAudio("....ftypM4A ".toByteArray()))
        assertEquals(FileType.Mpeg, sniffAudio(byteArrayOf(0xFF.toByte(), 0xFB.toByte(), 0x10)))
        assertEquals(FileType.Aac, sniffAudio(byteArrayOf(0xFF.toByte(), 0xF1.toByte(), 0x50)))
        assertNull(sniffAudio(byteArrayOf(0xFF.toByte())))
    }
}

class TextsStorePagesTest {
    @Test
    fun movesKeepIdsAndOrder() = runTest {
        withStore {
            val text = store.createText(notes(), listOf("a", "b", "c").map(::paste))
            val (a, b, c) = text.pages.map { it.id }
            suspend fun order() = store.text(text.head.id)!!.pages.map { it.content }

            store.updatePage(text.head.id, c, move = Placement.First)
            assertEquals(listOf("c", "a", "b"), order())
            store.updatePage(text.head.id, c, move = Placement.After(a))
            assertEquals(listOf("a", "c", "b"), order())
            store.updatePage(text.head.id, a, move = Placement.After(b))
            assertEquals(listOf("c", "b", "a"), order())
            assertEquals(setOf(a, b, c), store.text(text.head.id)!!.pages.map { it.id }.toSet())
            assertFailsWith<UnknownPage> { store.updatePage(text.head.id, a, move = Placement.After(a)) }
            assertFailsWith<UnknownPage> { store.updatePage(text.head.id, a, move = Placement.After("nope")) }
        }
    }

    @Test
    fun manyInsertsBetweenTwoPagesKeepTheirOrder() = runTest {
        withStore {
            val text = store.createText(notes(), listOf(paste("first"), paste("last")))
            val first = text.pages[0].id
            repeat(60) { store.addPages(text.head.id, listOf(paste("n$it")), Placement.After(first)) }
            val contents = store.text(text.head.id)!!.pages.map { it.content }
            assertEquals("first", contents.first())
            assertEquals("last", contents.last())
            assertEquals((59 downTo 0).map { "n$it" }, contents.subList(1, 61))
        }
    }

    @Test
    fun editingBumpsTheRevisionAndRetiresTheTranslation() = runTest {
        withStore {
            val text = store.createText(notes(), listOf(paste("a")))
            val page = text.pages[0]
            val translation = com.ianhuntisaak.defs.core.reader.PageTranslation(listOf("a"), listOf("A"))
            assertEquals(translation, store.saveTranslation(text.head.id, page.id, 1, translation)!!.translation)
            assertEquals(2, store.updatePage(text.head.id, page.id, content = "b")!!.revision)
            assertNull(store.page(text.head.id, page.id)!!.translation)
            assertEquals(409, assertFailsWith<ClientError> { store.saveTranslation(text.head.id, page.id, 1, translation) }.status)
            assertEquals(2, store.updatePage(text.head.id, page.id, content = "b")!!.revision)
        }
    }

    @Test
    fun aTextKeepsItsLastPageAndForgetsADeletedLastPageId() = runTest {
        withStore {
            val text = store.createText(notes(), listOf("a", "b").map(::paste))
            val (a, b) = text.pages.map { it.id }
            store.updateText(text.head.id, lastPage = LastPageChange.Set(b))
            assertTrue(store.deletePage(text.head.id, b))
            assertNull(store.head(text.head.id)!!.lastPageId)
            assertEquals(400, assertFailsWith<ClientError> { store.deletePage(text.head.id, a) }.status)
            assertFailsWith<UnknownPage> { store.updateText(text.head.id, lastPage = LastPageChange.Set(b)) }
            assertFalse(store.deletePage(text.head.id, "missing"))
        }
    }

    @Test
    fun anAutoTitleFollowsTheFirstPageWithContentUntilTheTextIsNamed() = runTest {
        withStore {
            val text = store.createText(notes("", auto = true), listOf(photo(jpeg(1)), paste("Second page here")))
            assertEquals("Second page here", store.head(text.head.id)!!.title)
            val read = store.unreadImagePages(text.head.id).single()
            assertTrue(store.saveReadContent(text.head.id, read.pageId, read.image, "Heading\nbody", titleHint = "Hinted"))
            assertEquals("Hinted", store.head(text.head.id)!!.title)
            assertTrue(store.unreadImagePages(text.head.id).isEmpty())
            store.updateText(text.head.id, title = "Mine")
            store.updatePage(text.head.id, read.pageId, content = "Other")
            assertEquals("Mine", store.head(text.head.id)!!.title)
        }
    }
}

class TextsStoreMarksAndRecordingsTest {
    @Test
    fun aMarkOnlyUpgradesAndIsPerText() = runTest {
        withStore {
            val a = store.createText(notes(), listOf(paste("x"))).head.id
            assertNull(store.putMark("missing", "w", MarkState.Added))
            assertEquals(MarkState.LookedUp, store.putMark(a, "w", MarkState.LookedUp)!!.state)
            assertEquals(MarkState.Added, store.putMark(a, "w", MarkState.Added)!!.state)
            assertEquals(MarkState.Added, store.putMark(a, "w", MarkState.LookedUp)!!.state)
            assertEquals(listOf("w" to MarkState.Added), store.text(a)!!.marks.map { it.surface to it.state })
        }
    }

    @Test
    fun segmentsKeepTheirRecordedRevisionAndGoWithTheirPage() = runTest {
        withStore {
            val text = store.createText(notes(), listOf("a", "b").map(::paste))
            val (a, b) = text.pages.map { it.id }
            val rec = store.addRecording(text.head.id, RecordingKind.Self, "r", audio(1), 100, listOf(SegmentDraft(a, 0)))!!
            store.updatePage(text.head.id, a, content = "a2")
            val updated = store.updateRecording(text.head.id, rec.id, segments = listOf(SegmentDraft(b, 50), SegmentDraft(a, 0)))!!
            assertEquals(listOf(b to 1, a to 1), updated.segments.map { it.pageId to it.pageRevision })
            assertEquals(listOf<Long?>(50, 0), updated.segments.map { it.startMs })

            assertTrue(store.deletePage(text.head.id, a))
            assertEquals(listOf(b), store.recording(text.head.id, rec.id)!!.segments.map { it.pageId })
            assertNotNull(store.recordingFile(text.head.id, rec.id))
            assertTrue(store.deleteRecording(text.head.id, rec.id))
            assertFalse(store.deleteRecording(text.head.id, rec.id))
        }
    }

    @Test
    fun theSamePdfOpenedTwiceIsOneText() = runTest {
        withStore {
            val pdf = Upload("%PDF-1".toByteArray(), FileType.Pdf)
            val first = store.openPdfText("bn", "doc", NewPdf("doc.pdf", true, pdf), listOf("p1", null))
            val second = store.openPdfText("bn", "other", NewPdf("doc.pdf", true, pdf), listOf("p1", null))
            assertEquals(first.head.id, second.head.id)
            assertEquals(1, store.texts().size)
            assertEquals(first.head.id, store.findPdfText(fileHash(pdf.bytes), "bn")!!.id)
            assertNull(store.findPdfText(fileHash(pdf.bytes), "hi"))
        }
    }
}

class TextsStoreRouteRulesTest {
    @Test
    fun theCapOnPagesIsCheckedInTheWriteThatAddsThem() = runTest {
        withStore {
            val text = store.createText(notes(), listOf(paste("a")))
            store.addPages(text.head.id, listOf(paste("b"), paste("c")), maxPages = 3)
            val refused = assertFailsWith<ClientError> {
                store.addPages(text.head.id, listOf(photo(jpeg(7))), maxPages = 3)
            }
            assertEquals(400, refused.status)
            assertEquals(3, store.text(text.head.id)!!.pages.size)
            assertTrue(storedFiles().isEmpty(), "a refused add leaves no photo behind")
        }
    }

    @Test
    fun aReadPageTakesNoPhotoWhenTheKindOnlyAllowsUnreadOnes() = runTest {
        withStore {
            val text = store.createText(notes(), listOf(paste("read"), photo(jpeg(1))))
            val (read, unread) = text.pages
            val refused = assertFailsWith<ClientError> {
                store.setPageImage(text.head.id, read.id, jpeg(2), clearContent = false, requireUnread = true)
            }
            assertEquals(400, refused.status)
            assertNotNull(store.setPageImage(text.head.id, unread.id, jpeg(3), clearContent = false, requireUnread = true))
            assertEquals(setOf(file(jpeg(3))), storedFiles())
        }
    }
}
