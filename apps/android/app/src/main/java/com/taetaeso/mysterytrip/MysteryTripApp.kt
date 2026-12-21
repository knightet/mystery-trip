package com.taetaeso.mysterytrip

import android.app.Application
import com.taetaeso.mysterytrip.data.Catalog
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.RealTripApi
import com.taetaeso.mysterytrip.data.TripApi

/** Holds the few objects that live as long as the app. */
class MysteryTripApp : Application() {

    val tripApi: TripApi by lazy {
        if (BuildConfig.USE_FAKE_API) FakeTripApi { name -> readAsset("contracts/examples/$name.json") }
        else RealTripApi()
    }

    val catalog: Catalog by lazy { Catalog.load { name -> readAsset("contracts/config/$name.json") } }

    private fun readAsset(path: String): String = assets.open(path).bufferedReader().use { it.readText() }
}
