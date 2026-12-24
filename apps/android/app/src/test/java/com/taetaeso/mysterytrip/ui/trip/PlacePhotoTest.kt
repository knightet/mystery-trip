package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.ui.geometry.Size
import androidx.compose.ui.unit.IntSize
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.ContractJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PlacePhotoTest {
    @Test
    fun `a photo wider than its place loses its sides`() =
        assertEquals(IntSize(600, 600), cropOf(IntSize(940, 600), Size(1200f, 1200f)))

    @Test
    fun `a photo narrower than its place loses top and bottom`() =
        assertEquals(IntSize(940, 235), cropOf(IntSize(940, 627), Size(2000f, 500f)))

    @Test
    fun `the photo comes with the name, or not at all`() {
        val answer = Contracts.example("arrive_response")
        assertNull(ContractJson.decodeFromString<ArriveResponse>(answer).step.photoUrl)
        assertNull(ContractJson.decodeFromString<ArriveResponse>(answer.replace("\"photo_url\": null,", "")).step.photoUrl)
        val url = "https://tong.visitkorea.or.kr/photo.jpg"
        val withPhoto = answer.replace("\"photo_url\": null", "\"photo_url\": \"$url\"")
        assertEquals(url, ContractJson.decodeFromString<ArriveResponse>(withPhoto).step.photoUrl)
    }
}
