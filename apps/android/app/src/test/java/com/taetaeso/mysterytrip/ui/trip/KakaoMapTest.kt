package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.data.model.StepStatus
import com.taetaeso.mysterytrip.data.model.TripStep
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.OffsetDateTime

class KakaoMapTest {
    private fun place(name: String, url: String? = null) = TripStep.Revealed(
        seq = 1, status = StepStatus.ARRIVED, tags = emptyList(),
        plannedArriveAt = OffsetDateTime.parse("2026-12-24T10:00:00+09:00"),
        name = name, lat = null, lng = null,
        alightStop = null, kakaoPlaceUrl = url, missions = emptyList(), missionResult = null, arrivedAt = null,
    )

    @Test
    fun `the page of the place is used when there is one`() =
        assertEquals("https://place.map.kakao.com/1", place("성심당", "http://place.map.kakao.com/1").kakaoMap("대전"))

    @Test
    fun `without one it is searched by region and name, without the notes in brackets`() =
        assertEquals(
            "https://map.kakao.com/link/search/%EA%B8%88%EC%82%B0%20%EC%9B%90%EA%B3%A8%EC%8B%9D%EB%8B%B9",
            place("원골식당(인삼어죽)").kakaoMap("금산"),
        )
}
