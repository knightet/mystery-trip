package com.taetaeso.mysterytrip

import android.app.Application
import android.graphics.BitmapFactory
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import com.kakao.vectormap.KakaoMapSdk
import com.taetaeso.mysterytrip.alert.OneAlarm
import com.taetaeso.mysterytrip.alert.ReturnAlarm
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.BaseMemory
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.PlacePhotos
import com.taetaeso.mysterytrip.data.RealTripApi
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.WayMemory
import java.time.Clock
import kotlin.time.Duration.Companion.seconds

/** Holds the few objects that live as long as the app. */
class MysteryTripApp : Application() {

    val tripApi: TripApi by lazy {
        if (BuildConfig.USE_FAKE_API) FakeTripApi(4.seconds) { name -> readAsset("contracts/examples/$name.json") }
        else RealTripApi(BuildConfig.API_BASE_URL)
    }

    val catalog: Catalog by lazy { Catalog.load { name -> readAsset("contracts/config/$name.json") } }

    val planner: CoursePlanner by lazy { CoursePlanner(tripApi) }

    val diary: TripDiary by lazy { TripDiary.on(this) }

    val ways = WayMemory()

    val bases = BaseMemory()

    val placePhotos = PlacePhotos { bytes -> BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() }

    val clock: Clock = Clock.systemUTC()

    val returnAlert: ReturnAlert by lazy { OneAlarm(ReturnAlarm(this), clock) }

    /**
     * Starts the Kakao SDK the first time a map is needed. False without a key, and on a processor the SDK
     * is not made for, such as that of the usual emulator. The app then does without a map.
     */
    val hasMap: Boolean by lazy {
        val key = BuildConfig.KAKAO_NATIVE_APP_KEY
        if (key.isBlank()) return@lazy false
        try {
            KakaoMapSdk.init(this, key)
            true
        } catch (_: UnsatisfiedLinkError) {
            false
        }
    }

    private fun readAsset(path: String): String = assets.open(path).bufferedReader().use { it.readText() }
}

/** The app object, for screens that build their ViewModel from it. */
@Composable
@ReadOnlyComposable
fun mysteryTripApp(): MysteryTripApp = LocalContext.current.applicationContext as MysteryTripApp
