package com.taetaeso.mysterytrip.data

import androidx.datastore.core.DataStore
import androidx.datastore.core.DataStoreFactory
import androidx.datastore.core.handlers.ReplaceFileCorruptionHandler
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.CourseCard
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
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
import java.time.LocalDate
import java.time.LocalTime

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

    private val today = LocalDate.of(2026, 12, 23)
    private val summary = ContractJson.decodeFromString<TripSummary>(Contracts.example("trip_summary"))
    private val server = ContractJson.decodeFromString<TripCreateResponse>(Contracts.example("trip_create_response")).trip

    private suspend fun TripDiary.begin(code: String, date: LocalDate, departAt: LocalTime = LocalTime.of(9, 30)) =
        begin(code, card, TripWish(men = 2, women = 1, date = date, departAt = departAt), stops = 4)

    private fun TripDiary.codes() = trips.map { it.code }

    @Test
    fun `a trip is still there after closing the app`() {
        session {
            assertTrue(it.trips.isEmpty())
            it.begin("K7QF2M9X", today)
            it.note("K7QF2M9X", 2, "둘째")
            it.note("K7QF2M9X", 1, "첫째")
        }
        session {
            val trip = it.trips.single()
            assertEquals("K7QF2M9X", trip.code)
            assertEquals(card, trip.course)
            assertEquals(listOf("2026-12-23", "09:30", card.region), listOf(trip.date, trip.departAt, trip.region))
            assertEquals(listOf(3, 4), listOf(trip.people, trip.stops))
            assertEquals(listOf("첫째", "둘째"), it.notes("K7QF2M9X").values.toList())
        }
    }

    @Test
    fun `three trips all stay, and deleting one leaves the others and their notes`() {
        session {
            listOf("TODAY" to today, "LATER" to today.plusDays(3), "SOON" to today.plusDays(1)).forEach { (code, date) ->
                it.begin(code, date)
                it.note(code, 1, "$code 기록")
            }
        }
        session {
            assertEquals(listOf("TODAY"), it.goingOn(today).map { trip -> trip.code })
            assertEquals(listOf(today.plusDays(1), today.plusDays(3)), it.planned(today).keys.toList())
            it.forget("SOON")
        }
        session {
            assertEquals(listOf("LATER", "TODAY"), it.codes())
            assertEquals(mapOf(1 to "LATER 기록"), it.notes("LATER"))
            assertEquals(mapOf(1 to "TODAY 기록"), it.notes("TODAY"))
            assertTrue(it.notes("SOON").isEmpty())
        }
    }

    @Test
    fun `going on starts nearest to today, planned by day and then by departure`() = session {
        it.begin("OLD", today.minusDays(5))
        it.begin("TODAY", today)
        it.begin("YESTERDAY", today.minusDays(1))
        it.begin("LATE", today.plusDays(2), LocalTime.of(11, 0))
        it.begin("EARLY", today.plusDays(2), LocalTime.of(8, 0))

        assertEquals(listOf("TODAY", "YESTERDAY", "OLD"), it.goingOn(today).map { trip -> trip.code })
        assertEquals(listOf("EARLY", "LATE"), it.planned(today).getValue(today.plusDays(2)).map { trip -> trip.code })
        // Once its day has come it is one to go on with.
        assertTrue(it.planned(today.plusDays(2)).isEmpty())
    }

    @Test
    fun `a finished trip becomes the latest memory and the others stay`() {
        session {
            it.begin("AAAAAAAA", today)
            it.finish("AAAAAAAA", summary)
            it.begin("BBBBBBBB", today)
            it.begin("CCCCCCCC", today.plusDays(1))
            it.note("BBBBBBBB", 1, "둘째 여행")
            it.note("CCCCCCCC", 1, "셋째 여행")
            it.finish("AAAAAAAA", summary) // looked at again
            assertEquals(listOf("CCCCCCCC", "BBBBBBBB"), it.codes())
            it.finish("BBBBBBBB", summary)
        }
        session {
            assertEquals(listOf("CCCCCCCC"), it.codes())
            assertEquals(mapOf(1 to "셋째 여행"), it.notes("CCCCCCCC"))
            assertEquals(listOf("BBBBBBBB", "AAAAAAAA"), it.past.map { trip -> trip.code })
            val latest = it.past.first()
            assertEquals(listOf("둘째 여행"), latest.notes.values.toList())
            assertEquals(card, latest.course)
            assertEquals(listOf(summary.tripDate, summary.region), listOf(latest.date, latest.region))
            assertEquals(listOf(summary.visited, summary.stamps), listOf(latest.visited, latest.stamps))
            assertEquals("the whole course, passed by or not", summary.steps.size, latest.stops)
            it.forget("BBBBBBBB") // a memory is not a trip to delete
            assertEquals(2, it.past.size)
        }
    }

    @Test
    fun `the trip of an older diary is kept and gets its day from the server`() {
        val course = ContractJson.encodeToString(CourseCard.serializer(), card)
        val old = server.shareCode
        file.writeText("""{"code":"$old","course":$course,"notes":{"1":"첫째"},"past":[]}""")
        session {
            val trip = it.trips.single()
            assertNull(trip.date)
            assertEquals(card, trip.course)
            assertEquals(listOf("첫째"), it.notes(old).values.toList())
            // Nobody knows its day yet, so it is one to go on with.
            assertEquals(listOf(old), it.goingOn(today).map { t -> t.code })
            it.begin("NEWTRIP0", today.plusDays(1))
            it.fill(server)
        }
        session {
            val trip = it.trips.single { t -> t.code == old }
            assertEquals(server.tripDate, trip.date)
            assertEquals(server.steps.size, trip.stops)
            assertNull(trip.people)
            assertEquals(listOf("첫째"), it.notes(old).values.toList())
            val before = LocalDate.parse(server.tripDate).minusDays(1)
            assertTrue(old in it.planned(before).values.flatten().map { t -> t.code })
            assertEquals(2, it.trips.size)
        }
    }

    @Test
    fun `an older diary with only a code can still be read`() {
        file.writeText("""{"code":"K7QF2M9X","notes":{"1":"첫째"}}""")
        session {
            assertEquals(listOf("K7QF2M9X"), it.codes())
            assertTrue(it.past.isEmpty())
        }
    }

    @Test
    fun `nothing is left of a trip that got lost`() {
        session {
            it.begin("K7QF2M9X", today)
            it.note("K7QF2M9X", 1, "비밀")
            it.forget("K7QF2M9X")
        }
        session { assertTrue(it.trips.isEmpty()) }
        assertEquals("""{"trips":[],"past":[]}""", file.readText())
    }

    @Test
    fun `a file that cannot be read counts as no trip`() {
        file.writeText("{ not json")
        session { assertTrue(it.trips.isEmpty()) }
    }

    @Test
    fun `without room on the phone the trip goes on`() = runBlocking {
        val full = object : DataStore<TripDiary.Page> {
            override val data: Flow<TripDiary.Page> = flow { throw IOException() }
            override suspend fun updateData(transform: suspend (t: TripDiary.Page) -> TripDiary.Page) = throw IOException()
        }
        val diary = TripDiary(full)
        diary.open()
        diary.begin("K7QF2M9X", today)
        assertEquals(listOf("K7QF2M9X"), diary.codes())
    }
}
