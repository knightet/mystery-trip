package com.taetaeso.mysterytrip.data

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import kotlin.time.Duration.Companion.milliseconds

class PlacePhotosTest {
    private val server = MockWebServer().apply { start() }
    private val url = server.url("/photo.jpg").toString()
    private val photos = PlacePhotos(1.milliseconds) { bytes -> String(bytes).takeIf { it != "broken" } }

    @After fun tearDown() = server.shutdown()

    private fun answer(body: String, status: Int = 200) = server.enqueue(MockResponse().setResponseCode(status).setBody(body))

    @Test
    fun `a photo is asked for once`() = runBlocking {
        answer("photo")
        assertNull(photos.known(url))
        assertEquals("photo", photos.fetch(url))
        assertEquals("photo", photos.known(url))
        assertEquals("photo", photos.fetch(url))
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `it is asked for again when the net fails`() = runBlocking {
        answer("", status = 503)
        answer("photo")
        assertEquals("photo", photos.fetch(url))
    }

    @Test
    fun `without an answer there is no photo`() = runBlocking {
        repeat(3) { answer("", status = 404) }
        assertNull(photos.fetch(url))
        assertEquals(3, server.requestCount)
    }

    @Test
    fun `what cannot be read is no photo, and is not asked for again`() = runBlocking {
        answer("broken")
        assertNull(photos.fetch(url))
        assertNull(photos.known(url))
        assertEquals(1, server.requestCount)
    }
}
