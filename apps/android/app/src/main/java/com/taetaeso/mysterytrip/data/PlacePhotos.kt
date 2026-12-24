package com.taetaeso.mysterytrip.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.time.Duration
import kotlin.time.Duration as Wait
import kotlin.time.Duration.Companion.seconds

/**
 * Fetches the photos of places, made into a [Picture] by [read]. Only the last one is kept, in memory: it is the
 * place the traveller is at, whose page comes and goes with every turn of the phone.
 *
 * A photo is never needed, so whatever goes wrong only means that there is none.
 */
class PlacePhotos<Picture : Any>(private val pause: Wait = 3.seconds, private val read: (ByteArray) -> Picture?) {

    private val client = OkHttpClient.Builder()
        .connectTimeout(Duration.ofSeconds(10))
        .readTimeout(Duration.ofSeconds(20))
        .build()

    @Volatile
    private var last: Pair<String, Picture>? = null

    /** The photo at [url] if it has been fetched already. */
    fun known(url: String): Picture? = last?.takeIf { it.first == url }?.second

    /** Tries a few times, as the net is often weak where trips go. */
    suspend fun fetch(url: String): Picture? = known(url) ?: withContext(Dispatchers.IO) {
        repeat(TRIES) { tried ->
            if (tried > 0) delay(pause)
            try {
                // A photo that is there but cannot be read will not get better.
                download(url)?.let { bytes -> return@withContext read(bytes)?.also { last = url to it } }
            } catch (_: IOException) {
                // Try again.
            }
        }
        null
    }

    /** Null when the answer is not a photo, or one far larger than any the server knows of. */
    private fun download(url: String): ByteArray? =
        client.newCall(Request.Builder().url(url).build()).execute().use { answer ->
            val body = answer.body
            if (!answer.isSuccessful || body == null || body.contentLength() > LARGEST) null else body.bytes()
        }

    private companion object {
        const val TRIES = 3
        const val LARGEST = 10_000_000L
    }
}
