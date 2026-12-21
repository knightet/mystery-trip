package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.Json
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * JSON settings for everything defined in packages/contracts/openapi.yaml.
 * Unknown keys are skipped so an added server field cannot break an installed app;
 * a null request field is left out instead of being sent as null.
 */
val ContractJson = Json {
    ignoreUnknownKeys = true
    encodeDefaults = true
    explicitNulls = false
}

val Seoul: ZoneId = ZoneId.of("Asia/Seoul")

private val HourMinute = DateTimeFormatter.ofPattern("HH:mm")

/** Clock time in Korea, whatever time zone the phone is set to. */
fun OffsetDateTime.inSeoul(): String = atZoneSameInstant(Seoul).format(HourMinute)

typealias ServerTime = @Serializable(with = ServerTimeSerializer::class) OffsetDateTime

object ServerTimeSerializer : KSerializer<OffsetDateTime> {
    override val descriptor = PrimitiveSerialDescriptor("ServerTime", PrimitiveKind.STRING)
    override fun deserialize(decoder: Decoder): OffsetDateTime = OffsetDateTime.parse(decoder.decodeString())
    override fun serialize(encoder: Encoder, value: OffsetDateTime) =
        encoder.encodeString(DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(value))
}
