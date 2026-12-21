package com.taetaeso.mysterytrip.ui

import androidx.compose.runtime.Composable
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.taetaeso.mysterytrip.ui.courses.CoursesScreen
import com.taetaeso.mysterytrip.ui.generating.GeneratingScreen
import com.taetaeso.mysterytrip.ui.returning.ReturnScreen
import com.taetaeso.mysterytrip.ui.start.StartScreen
import com.taetaeso.mysterytrip.ui.summary.SummaryScreen
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripScreen
import kotlinx.serialization.Serializable

@Serializable data object Start
@Serializable data object Generating
@Serializable data object Courses
@Serializable data class Trip(val code: String)
@Serializable data object Return
@Serializable data object Summary

@Composable
fun MysteryTripNavigation(nav: NavHostController = rememberNavController()) {
    NavHost(nav, startDestination = Start) {
        composable<Start> {
            SecretTheme(Night) { StartScreen(onNext = { nav.navigate(Generating) }) }
        }
        composable<Generating> {
            // Going back from the courses returns to the form, not to the waiting screen.
            SecretTheme(Night) { GeneratingScreen(onDone = { nav.replace(Generating, with = Courses) }, onGiveUp = { nav.popBackStack() }) }
        }
        composable<Courses> {
            // Once the trip has begun there is no way back to choosing.
            SecretTheme(Night) { CoursesScreen(onBack = { nav.popBackStack() }, onLeave = { nav.replace(Start, with = Trip(it)) }) }
        }
        composable<Trip> { entry ->
            SecretTheme(Night) { TripScreen(onNext = { nav.replace(entry.toRoute<Trip>(), with = Return) }) }
        }
        composable<Return> {
            SecretTheme(Night) { ReturnScreen(onNext = { nav.replace(Return, with = Summary) }) }
        }
        composable<Summary> {
            SecretTheme(Day) { SummaryScreen(onNext = { nav.replace(Summary, with = Start) }) }
        }
    }
}

/** Goes to [with] and forgets [screen] and everything opened after it. */
private fun NavHostController.replace(screen: Any, with: Any) {
    navigate(with) {
        popUpTo(screen) { inclusive = true }
        launchSingleTop = true
    }
}
