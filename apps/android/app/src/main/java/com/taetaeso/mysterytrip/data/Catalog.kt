package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.Intensity
import com.taetaeso.mysterytrip.data.model.Region
import com.taetaeso.mysterytrip.data.model.RegionsResponse
import com.taetaeso.mysterytrip.data.model.RevealMode
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Names of the choices the team manages in packages/contracts/config.
 * The server sends regions and categories by their Korean name, which is also the key here.
 */
class Catalog(
    private val categories: List<Category>,
    private val regions: List<Region>,
    val intensities: List<IntensityOption>,
    val revealModes: List<RevealModeOption>,
    /** Closer than this many metres counts as being there. */
    val arrivalRadius: Int,
) {
    fun category(nameKo: String, english: Boolean): String =
        categories.find { it.nameKo == nameKo }?.nameEn?.takeIf { english } ?: nameKo

    /** The Korean names of the regions a trip can start from and end in. Trips go only to some of them, see [Region.startOnly]. */
    val regionNames: List<String> get() = regions.filter { it.enabled }.map { it.nameKo }

    fun region(nameKo: String, english: Boolean): String =
        regions.find { it.nameKo == nameKo }?.nameEn?.takeIf { english } ?: nameKo

    @Serializable
    data class Category(
        val code: String,
        @SerialName("name_ko") val nameKo: String,
        @SerialName("name_en") val nameEn: String,
        val enabled: Boolean,
    )

    @Serializable
    data class IntensityOption(
        val code: Intensity,
        @SerialName("name_ko") val nameKo: String,
        @SerialName("name_en") val nameEn: String,
        @SerialName("place_count") val placeCount: Int,
    )

    @Serializable
    data class RevealModeOption(
        val code: RevealMode,
        @SerialName("name_ko") val nameKo: String,
        @SerialName("name_en") val nameEn: String,
    )

    @Serializable
    private data class Categories(val categories: List<Category>)

    @Serializable
    private data class Intensities(val intensities: List<IntensityOption>)

    @Serializable
    private data class RevealModes(@SerialName("reveal_modes") val revealModes: List<RevealModeOption>)

    @Serializable
    private data class Rules(@SerialName("arrival_radius_m") val arrivalRadius: Int)

    companion object {
        /** @param readConfig returns the text of a config file, given its name without ".json" */
        fun load(readConfig: (String) -> String) = Catalog(
            categories = ContractJson.decodeFromString<Categories>(readConfig("categories")).categories,
            regions = ContractJson.decodeFromString<RegionsResponse>(readConfig("regions")).regions,
            intensities = ContractJson.decodeFromString<Intensities>(readConfig("intensity")).intensities,
            revealModes = ContractJson.decodeFromString<RevealModes>(readConfig("reveal_modes")).revealModes,
            arrivalRadius = ContractJson.decodeFromString<Rules>(readConfig("rules")).arrivalRadius,
        )
    }
}
