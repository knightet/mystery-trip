package com.taetaeso.mysterytrip

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.view.WindowCompat
import com.taetaeso.mysterytrip.ui.MysteryTripNavigation

class MainActivity : ComponentActivity() {

    /** Code of the trip whose way home was asked for by tapping the notification. */
    private var wayHome by mutableStateOf<String?>(null)

    override fun attachBaseContext(newBase: Context) = super.attachBaseContext(newBase.inChosenLanguage())

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(R.style.Theme_MysteryTrip)
        super.onCreate(savedInstanceState)
        // Bar icon colours are set by SecretTheme, because they change with the stage of the trip.
        WindowCompat.enableEdgeToEdge(window)
        // The same intent comes back when the screen is rebuilt or opened from the recent apps.
        val again = savedInstanceState != null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        if (!again) wayHome = intent.getStringExtra(WAY_HOME)
        setContent { MysteryTripNavigation(wayHome, onWayHomeShown = { wayHome = null }) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra(WAY_HOME)?.let { wayHome = it }
    }

    companion object {
        private const val WAY_HOME = "way_home"

        fun wayHome(context: Context, code: String): Intent = Intent(context, MainActivity::class.java)
            .setFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(WAY_HOME, code)
    }
}
