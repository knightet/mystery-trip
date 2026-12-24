package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class HealthResponse(val status: String)

@Serializable
data class RegionsResponse(val regions: List<Region>)

@Serializable
data class Region(
    val code: String,
    @SerialName("name_ko") val nameKo: String,
    @SerialName("name_en") val nameEn: String,
    val enabled: Boolean,
    /** True for a region like Daejeon or Seoul: a trip can start and end there, but never goes there. */
    @SerialName("start_only") val startOnly: Boolean? = null,
)

/** Body of every failed answer. The messages are written for the traveller and shown as they are. */
@Serializable
data class ApiError(
    val code: String,
    @SerialName("message_ko") val messageKo: String,
    @SerialName("message_en") val messageEn: String,
    @SerialName("request_id") val requestId: String? = null,
)
