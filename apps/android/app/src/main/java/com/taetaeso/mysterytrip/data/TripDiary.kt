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
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.coroutines.flow.first
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/**
 * The one trip going on, the trips that are over, and what their summaries show but the server does not keep.
 * It survives the app being closed and never leaves this phone. Where the traveller is and what Kakao answers
 * do not belong in here.
 */
class TripDiary(private val file: DataStore<Page>) {

    /** @param code of the trip, null while there is none */
    @Serializable
    data class Page(
        val code: String? = null,
        val course: CourseCard? = null,
        val notes: Map<Int, String> = emptyMap(),
        val past: List<PastTrip> = emptyList(),
    )

    /** @param visited places the traveller really was at */
    @Serializable
    data class PastTrip(
        val code: String,
        val date: String,
        val region: String,
        val visited: Int,
        val stamps: Int,
        val course: CourseCard?,
        val notes: Map<Int, String>,
    )

    private var page by mutableStateOf(Page())

    /** False until [open] is through: then the diary may look empty without being so. */
    var isOpen = false
        private set

    /** The trip to go on with. */
    val code: String? get() = page.code

    /** The course as it was offered. */
    val course: CourseCard? get() = page.course

    /** Lines written for the note and game missions, by stop. */
    val notes: Map<Int, String> get() = page.notes.toSortedMap()

    /** Trips that are over, the latest first. */
    val past: List<PastTrip> get() = page.past

    suspend fun open() {
        if (isOpen) return
        page = try {
            file.data.first()
        } catch (_: IOException) {
            Page()
        }
        isOpen = true
    }

    suspend fun begin(code: String, course: CourseCard) = write(Page(code, course, past = page.past))

    suspend fun note(seq: Int, text: String) = write(page.copy(notes = page.notes + (seq to text)))

    /** The trip is over and becomes a memory. Asking for the summary of an earlier trip changes nothing. */
    suspend fun finish(code: String, summary: TripSummary) {
        if (code != page.code) return
        val trip = PastTrip(code, summary.tripDate, summary.region, summary.visited, summary.stamps, course, notes)
        write(Page(past = listOf(trip) + page.past.filter { it.code != code }))
    }

    /** Forgets the trip going on, because the server no longer knows it. */
    suspend fun clear() = write(Page(past = page.past))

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
