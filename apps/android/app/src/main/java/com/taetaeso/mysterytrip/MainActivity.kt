package com.taetaeso.mysterytrip

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.core.view.WindowCompat
import com.taetaeso.mysterytrip.ui.MysteryTripNavigation

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Bar icon colours are set by SecretTheme, because they change with the stage of the trip.
        WindowCompat.enableEdgeToEdge(window)
        setContent { MysteryTripNavigation() }
    }
}
