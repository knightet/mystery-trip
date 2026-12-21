package com.taetaeso.mysterytrip.data

import androidx.datastore.core.DataStore
import androidx.datastore.core.DataStoreFactory
import androidx.datastore.core.handlers.ReplaceFileCorruptionHandler
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException

class TripDiaryTest {

    @get:Rule val folder = TemporaryFolder()
    private val file by lazy { File(folder.root, "trip.json") }
    private val card = ContractJson.decodeFromString<GenerateResponse>(Contracts.example("generate_response_partial")).cards.first()

    /** What the app does between being started and being closed. */
    private fun session(use: suspend (TripDiary) -> Unit) = runBlocking {
        val job = Job()
        val store = DataStoreFactory.create(
            TripDiary.PageSerializer,
            ReplaceFileCorruptionHandler { TripDiary.Page() },
            scope = CoroutineScope(Dispatchers.IO + job),
        ) { file }
        use(TripDiary(store).apply { open() })
        job.cancelAndJoin()
    }

    @Test
    fun `a trip is still there after closing the app`() {
        session {
            assertNull(it.code)
            it.begin("K7QF2M9X", card)
            it.note(2, "둘째")
            it.note(1, "첫째")
        }
        session {
            assertEquals("K7QF2M9X", it.code)
            assertEquals(card, it.course)
            assertEquals(listOf("첫째", "둘째"), it.notes.values.toList())
        }
    }

    @Test
    fun `a finished trip becomes the latest memory`() {
        val summary = ContractJson.decodeFromString<TripSummary>(Contracts.example("trip_summary"))
        session {
            it.begin("AAAAAAAA", card)
            it.finish("AAAAAAAA", summary)
            it.begin("BBBBBBBB", card)
            it.note(1, "둘째 여행")
            it.finish("AAAAAAAA", summary) // looked at again
            assertEquals("BBBBBBBB", it.code)
            it.finish("BBBBBBBB", summary)
        }
        session {
            assertNull(it.code)
            assertEquals(listOf("BBBBBBBB", "AAAAAAAA"), it.past.map { trip -> trip.code })
            val latest = it.past.first()
            assertEquals(listOf("둘째 여행"), latest.notes.values.toList())
            assertEquals(card, latest.course)
            assertEquals(listOf(summary.tripDate, summary.region), listOf(latest.date, latest.region))
            assertEquals(listOf(summary.visited, summary.stamps), listOf(latest.visited, latest.stamps))
            it.clear()
            assertEquals(2, it.past.size)
        }
    }

    @Test
    fun `a diary from before there were memories can still be read`() {
        file.writeText("""{"code":"K7QF2M9X","notes":{"1":"첫째"}}""")
        session {
            assertEquals("K7QF2M9X", it.code)
            assertTrue(it.past.isEmpty())
        }
    }

    @Test
    fun `nothing is left of a trip that got lost`() {
        session { it.begin("K7QF2M9X", card); it.note(1, "비밀"); it.clear() }
        session {
            assertNull(it.code)
            assertNull(it.course)
            assertTrue(it.notes.isEmpty())
        }
        assertEquals("""{"notes":{},"past":[]}""", file.readText())
    }

    @Test
    fun `a new trip starts without the notes of the last one`() = session {
        it.begin("AAAAAAAA", card)
        it.note(1, "지난 여행")
        it.begin("BBBBBBBB", card)
        assertTrue(it.notes.isEmpty())
    }

    @Test
    fun `a file that cannot be read counts as no trip`() {
        file.writeText("{ not json")
        session { assertNull(it.code) }
    }

    @Test
    fun `without room on the phone the trip goes on`() = runBlocking {
        val full = object : DataStore<TripDiary.Page> {
            override val data: Flow<TripDiary.Page> = flow { throw IOException() }
            override suspend fun updateData(transform: suspend (t: TripDiary.Page) -> TripDiary.Page) = throw IOException()
        }
        val diary = TripDiary(full)
        diary.open()
        diary.begin("K7QF2M9X", card)
        assertEquals("K7QF2M9X", diary.code)
    }
}
