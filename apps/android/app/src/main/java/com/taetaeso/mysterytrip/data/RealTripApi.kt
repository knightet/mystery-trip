package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import com.taetaeso.mysterytrip.data.model.ArriveRequest
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.BasePlaces
import com.taetaeso.mysterytrip.data.model.DepartureRoute
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import com.taetaeso.mysterytrip.data.model.HealthResponse
import com.taetaeso.mysterytrip.data.model.MissionRequest
import com.taetaeso.mysterytrip.data.model.MissionResponse
import com.taetaeso.mysterytrip.data.model.RegionsResponse
import com.taetaeso.mysterytrip.data.model.ReturnRoute
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.StepRouteRequest
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripChatResponse
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripCreateResponse
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.serialization.SerializationException
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.RequestBody.Companion.toRequestBody
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import java.time.Duration

/**
 * The server at [baseUrl], which ends in /api/v1/. Nothing asked or answered is written to the log:
 * it would hold places that are still secret, and where the traveller is.
 */
class RealTripApi(baseUrl: String) : TripApi {

    // The server judges a picture and throws it away (B9-1, A6-1). When it cannot judge, it says to skip.
    override val takesPhotos = true

    private val routes = Retrofit.Builder()
        .baseUrl(baseUrl)
        .client(
            OkHttpClient.Builder()
                .connectTimeout(Duration.ofSeconds(15))
                // Making courses may take a minute, and a server that has gone to sleep needs another to wake up.
                .readTimeout(Duration.ofMinutes(2))
                .writeTimeout(Duration.ofSeconds(60))
                .build(),
        )
        .addConverterFactory(ContractJson.asConverterFactory("application/json".toMediaType()))
        .build()
        .create(Routes::class.java)

    override suspend fun getHealth() = ask { getHealth() }
    override suspend fun listRegions() = ask { listRegions() }
    override suspend fun findBasePlaces(request: DepartureRouteRequest) = ask { findBasePlaces(request) }
    override suspend fun generateCourses(request: GenerateRequest) = ask { generateCourses(request) }
    override suspend fun createTrip(request: TripCreateRequest) = ask { createTrip(request) }
    override suspend fun getTrip(code: String) = ask { getTrip(code) }
    override suspend fun getStepRoute(code: String, seq: Int) = ask { getStepRoute(code, seq) }
    override suspend fun getStepRouteFromHere(code: String, seq: Int, request: StepRouteRequest) =
        ask { getStepRouteFromHere(code, seq, request) }
    override suspend fun getDepartureRoute(code: String, request: DepartureRouteRequest) = ask { getDepartureRoute(code, request) }
    override suspend fun getReturnRoute(code: String, request: DepartureRouteRequest) = ask { getReturnRoute(code, request) }
    override suspend fun arriveStep(code: String, seq: Int, request: ArriveRequest) = ask { arriveStep(code, seq, request) }

    override suspend fun submitMission(code: String, seq: Int, request: MissionRequest, photo: ByteArray?) = ask {
        if (photo == null) submitMission(code, seq, request) else submitPhoto(code, seq, form(request, photo))
    }

    override suspend fun advanceTrip(code: String) = ask { advanceTrip(code) }
    override suspend fun chatTrip(code: String, request: TripChatRequest) = ask { chatTrip(code, request) }
    override suspend fun applyTripChange(code: String, changeId: String) = ask { applyTripChange(code, changeId) }
    override suspend fun getTripSummary(code: String) = ask { getTripSummary(code) }

    private suspend fun <T> ask(question: suspend Routes.() -> T): T =
        try {
            routes.question()
        } catch (e: HttpException) {
            throw e.error()?.let(::ApiException) ?: e
        }

    /** What the server says went wrong. Null when the answer came from something in front of it, such as the host. */
    private fun HttpException.error(): ApiError? =
        try {
            response()?.errorBody()?.string()?.let { ContractJson.decodeFromString<ApiError>(it) }
        } catch (_: SerializationException) {
            null
        }

    private fun form(request: MissionRequest, photo: ByteArray): MultipartBody =
        MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("mission_id", request.missionId)
            .addFormDataPart("action", request.action.name)
            .apply { request.answer?.let { addFormDataPart("answer", it) } }
            // PhotoInput always makes a JPEG.
            .addFormDataPart("photo", "photo.jpg", photo.toRequestBody("image/jpeg".toMediaType()))
            .build()

    private interface Routes {
        @GET("health")
        suspend fun getHealth(): HealthResponse

        @GET("regions")
        suspend fun listRegions(): RegionsResponse

        @POST("base-places")
        suspend fun findBasePlaces(@Body request: DepartureRouteRequest): BasePlaces

        @POST("courses/generate")
        suspend fun generateCourses(@Body request: GenerateRequest): GenerateResponse

        @POST("trips")
        suspend fun createTrip(@Body request: TripCreateRequest): TripCreateResponse

        @GET("trips/{code}")
        suspend fun getTrip(@Path("code") code: String): TripPublic

        @GET("trips/{code}/steps/{seq}/route")
        suspend fun getStepRoute(@Path("code") code: String, @Path("seq") seq: Int): StepRoute

        // Here and below, the starting point goes in the body, so that it is never part of an address that may be logged.
        @POST("trips/{code}/steps/{seq}/route")
        suspend fun getStepRouteFromHere(@Path("code") code: String, @Path("seq") seq: Int, @Body request: StepRouteRequest): StepRoute

        @POST("trips/{code}/departure-route")
        suspend fun getDepartureRoute(@Path("code") code: String, @Body request: DepartureRouteRequest): DepartureRoute

        @POST("trips/{code}/return-route")
        suspend fun getReturnRoute(@Path("code") code: String, @Body request: DepartureRouteRequest): ReturnRoute

        @POST("trips/{code}/steps/{seq}/arrive")
        suspend fun arriveStep(@Path("code") code: String, @Path("seq") seq: Int, @Body request: ArriveRequest): ArriveResponse

        @POST("trips/{code}/steps/{seq}/mission")
        suspend fun submitMission(@Path("code") code: String, @Path("seq") seq: Int, @Body request: MissionRequest): MissionResponse

        @POST("trips/{code}/steps/{seq}/mission")
        suspend fun submitPhoto(@Path("code") code: String, @Path("seq") seq: Int, @Body form: MultipartBody): MissionResponse

        @POST("trips/{code}/advance")
        suspend fun advanceTrip(@Path("code") code: String): TripPublic

        @POST("trips/{code}/chat")
        suspend fun chatTrip(@Path("code") code: String, @Body request: TripChatRequest): TripChatResponse

        @POST("trips/{code}/changes/{changeId}/apply")
        suspend fun applyTripChange(@Path("code") code: String, @Path("changeId") changeId: String): TripPublic

        @GET("trips/{code}/summary")
        suspend fun getTripSummary(@Path("code") code: String): TripSummary
    }
}
