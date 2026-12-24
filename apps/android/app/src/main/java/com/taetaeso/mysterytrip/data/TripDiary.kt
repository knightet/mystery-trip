package com.taetaeso.mysterytrip.data

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.datastore.core.CorruptionException
import androidx.datastore.core.DataStore
import androidx.datastore.core.DataStoreFactory
import androidx.datastore.core.Serializer
import androidx.datastore.core.handlers.ReplaceFileCorruptionHandler
import androidx.datastore.dataStoreFile
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.CourseCard
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.coroutines.flow.first
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.time.LocalDate

/**
 * The trips that are not over, the trips that are over, and what their summaries show but the server does not keep.
 * It survives the app being closed and never leaves this phone. Where the traveller is and what Kakao answers
 * do not belong in here.
 */
class TripDiary(private val file: DataStore<Page>) {

    /**
     * @param trips not over yet, the one made last first
     * @param code with [course] and [notes], the one trip of a diary from when there was only one.
     *   [open] moves it into [trips]
     */
    @Serializable
    data class Page(
        val trips: List<OpenTrip> = emptyList(),
        val past: List<PastTrip> = emptyList(),
        val code: String? = null,
        val course: CourseCard? = null,
        val notes: Map<Int, String>? = null,
    )

    /**
     * A trip that is not over. What is null is not known: a trip from an older diary has only its code, course
     * and notes until [fill] adds what the server can tell.
     *
     * @param course as it was offered
     * @param date as yyyy-MM-dd
     * @param departAt the time the traveller chose to leave, as HH:mm
     * @param notes lines written for the note and game missions, by stop
     */
    @Serializable
    data class OpenTrip(
        val code: String,
        val course: CourseCard? = null,
        val date: String? = null,
        val region: String? = null,
        val people: Int? = null,
        val departAt: String? = null,
        val stops: Int? = null,
        val notes: Map<Int, String> = emptyMap(),
    ) {
        val day: LocalDate? get() = date?.let(LocalDate::parse)
    }

    /**
     * @param visited places the traveller really was at
     * @param stops places of the course, passed by or not. Null for a trip kept before this was
     */
    @Serializable
    data class PastTrip(
        val code: String,
        val date: String,
        val region: String,
        val visited: Int,
        val stamps: Int,
        val course: CourseCard?,
        val notes: Map<Int, String>,
        val stops: Int? = null,
    )

    private var page by mutableStateOf(Page())

    /** False until [open] is through: then the diary may look empty without being so. */
    var isOpen = false
        private set

    /** Trips that are not over, the one made last first. */
    val trips: List<OpenTrip> get() = page.trips

    /** Trips that are over, the latest first. */
    val past: List<PastTrip> get() = page.past

    /**
     * The trips to go on with: their day has come, or nobody knows it yet. The day nearest to [today] first.
     */
    fun goingOn(today: LocalDate): List<OpenTrip> =
        trips.filter { trip -> trip.day.let { it == null || it <= today } }.sortedByDescending { it.day ?: today }

    /** The trips whose day is still ahead of [today], by day, the nearest first. */
    fun planned(today: LocalDate): Map<LocalDate, List<OpenTrip>> =
        trips.filter { trip -> trip.day.let { it != null && it > today } }
            .sortedWith(compareBy({ it.date }, { it.departAt }))
            .groupBy { checkNotNull(it.day) }

    fun course(code: String): CourseCard? = find(code)?.course

    fun notes(code: String): Map<Int, String> = find(code)?.notes.orEmpty().toSortedMap()

    suspend fun open() {
        if (isOpen) return
        val read = try {
            file.data.first()
        } catch (_: IOException) {
            Page()
        }
        page = read.upToDate()
        isOpen = true
    }

    /** A new trip of [course], made for [wish]. Where the wish starts from is not kept. */
    suspend fun begin(code: String, course: CourseCard, wish: TripWish, stops: Int) {
        val trip = OpenTrip(
            code,
            course,
            date = wish.date.toString(),
            region = course.region,
            people = wish.men + wish.women,
            departAt = wish.departAt.toString(),
            stops = stops,
        )
        write(page.copy(trips = listOf(trip) + trips.filter { it.code != code }))
    }

    /** Adds what the server knows about a trip and the diary does not. */
    suspend fun fill(now: TripPublic) {
        val trip = find(now.shareCode) ?: return
        val filled = trip.copy(
            date = trip.date ?: now.tripDate,
            region = trip.region ?: now.region,
            stops = trip.stops ?: now.steps.size,
        )
        if (filled != trip) replace(filled)
    }

    suspend fun note(code: String, seq: Int, text: String) {
        val trip = find(code) ?: return
        replace(trip.copy(notes = trip.notes + (seq to text)))
    }

    /** The trip is over and becomes a memory. Asking for the summary of an earlier trip changes nothing. */
    suspend fun finish(code: String, summary: TripSummary) {
        val trip = find(code) ?: return
        val memory = PastTrip(
            code, summary.tripDate, summary.region, summary.visited, summary.stamps, trip.course, notes(code),
            stops = summary.steps.size,
        )
        write(Page(trips.filter { it.code != code }, listOf(memory) + past.filter { it.code != code }))
    }

    /** Forgets a trip that is not over: the traveller deleted it, or the server no longer knows it. */
    suspend fun forget(code: String) {
        if (find(code) != null) write(page.copy(trips = trips.filter { it.code != code }))
    }

    private fun find(code: String) = trips.find { it.code == code }

    private suspend fun replace(trip: OpenTrip) =
        write(page.copy(trips = trips.map { if (it.code == trip.code) trip else it }))

    private fun Page.upToDate() = Page(
        trips = listOfNotNull(code?.let { OpenTrip(it, course, region = course?.region, notes = notes.orEmpty()) }) + trips,
        past = past,
    )

    private suspend fun write(new: Page) {
        page = new
        try {
            file.updateData { new }
        } catch (_: IOException) {
            // No room on the phone. The trip goes on; it just cannot be picked up after closing the app.
        }
    }

    companion object {
        fun on(context: Context) = TripDiary(
            DataStoreFactory.create(PageSerializer, ReplaceFileCorruptionHandler { Page() }) { context.dataStoreFile("trip.json") },
        )
    }

    object PageSerializer : Serializer<Page> {
        override val defaultValue = Page()

        override suspend fun readFrom(input: InputStream): Page =
            try {
                ContractJson.decodeFromString(input.readBytes().decodeToString())
            } catch (e: SerializationException) {
                throw CorruptionException("The diary cannot be read", e)
            }

        override suspend fun writeTo(t: Page, output: OutputStream) =
            output.write(ContractJson.encodeToString(Page.serializer(), t).encodeToByteArray())
    }
}
