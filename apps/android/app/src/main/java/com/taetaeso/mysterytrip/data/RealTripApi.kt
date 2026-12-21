package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.TripCreateRequest

/** Placeholder until the server is connected (C6). Every call fails the way a server error would. */
class RealTripApi : TripApi {
    override suspend fun getHealth() = notConnected()
    override suspend fun listRegions() = notConnected()
    override suspend fun generateCourses(request: GenerateRequest) = notConnected()
    override suspend fun createTrip(request: TripCreateRequest) = notConnected()
    override suspend fun getTrip(code: String) = notConnected()
    override suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest) = notConnected()
    override suspend fun submitMission(code: String, seq: Int, request: MissionRequest, photo: ByteArray?) =
        notConnected()
    override suspend fun advanceTrip(code: String) = notConnected()
    override suspend fun getTripSummary(code: String) = notConnected()

    private fun notConnected(): Nothing = throw ApiException(
        ApiError(
            code = "NOT_CONNECTED",
            messageKo = "아직 서버에 연결되지 않았어요.",
            messageEn = "The app is not connected to the server yet.",
        ),
    )
}
