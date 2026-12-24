package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.ui.parts.SideButton
import java.net.URLEncoder

/** Menus and prices are not ours to keep, so they are read on Kakao Map. */
@Composable
fun KakaoMapButton(place: TripStep.Revealed, region: String) {
    val browser = LocalUriHandler.current
    SideButton(
        stringResource(R.string.place_kakao),
        { runCatching { browser.openUri(place.kakaoMap(region)) } },
        Modifier.fillMaxWidth(),
        icon = R.drawable.ic_out,
    )
}

/** The page of the place, or a search for it by name when we do not have one. */
internal fun TripStep.Revealed.kakaoMap(region: String): String =
    kakaoPlaceUrl?.replaceFirst("http://", "https://") ?: (SEARCH + "$region ${name.replace(Bracketed, " ").trim()}".encoded())

private fun String.encoded() = URLEncoder.encode(this, "UTF-8").replace("+", "%20")

private const val SEARCH = "https://map.kakao.com/link/search/"

private val Bracketed = Regex("""\s*[(\[].*?[)\]]""")
