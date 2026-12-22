package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.HealthResponse
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.RegionsResponse
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripSummary

/** The server, one function per operationId in openapi.yaml. A failed answer throws [ApiException]. */
interface TripApi {
    /** Whether photo missions can be handed in. When not, they can only be skipped. */
    val takesPhotos: Boolean

    suspend fun getHealth(): HealthResponse
    suspend fun listRegions(): RegionsResponse
    suspend fun generateCourses(request: GenerateRequest): GenerateResponse
    suspend fun createTrip(request: TripCreateRequest): TripCreateResponse
    suspend fun getTrip(code: String): TripPublic
    /** Only for the step that is open. No route is a normal answer: see [StepRoute.available]. */
    suspend fun getStepRoute(code: String, seq: Int): StepRoute
    /** The same from where the phone is now, which the server does not store. */
    suspend fun getStepRouteFromHere(code: String, seq: Int, request: StepRouteRequest): StepRoute
    /** Before the first ride. The starting point is not stored; no way is a normal answer, see [DepartureRoute.available]. */
    suspend fun getDepartureRoute(code: String, request: DepartureRouteRequest): DepartureRoute
    suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest = ArriveRequest()): ArriveResponse

    /** [photo] is a JPEG or PNG the server judges and throws away at once. */
    suspend fun submitMission(
        code: String,
        seq: Int,
        request: MissionRequest,
        photo: ByteArray? = null,
    ): MissionResponse

    suspend fun advanceTrip(code: String): TripPublic
    suspend fun getTripSummary(code: String): TripSummary
}

class ApiException(val error: ApiError) : Exception(error.code)
