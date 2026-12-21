package com.taetaeso.mysterytrip.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.courses.CoursesScreen
import com.taetaeso.mysterytrip.ui.generating.GeneratingScreen
import com.taetaeso.mysterytrip.ui.returning.ReturnScreen
import com.taetaeso.mysterytrip.ui.start.StartScreen
import com.taetaeso.mysterytrip.ui.summary.SummaryScreen
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripScreen
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable

@Serializable data object Start
@Serializable data object Generating
@Serializable data object Courses
@Serializable data class Trip(val code: String)
@Serializable data class Return(val code: String)
@Serializable data class Summary(val code: String)

/** Opens the diary first: a trip that was going on when the app was closed is gone on with. */
@Composable
fun MysteryTripNavigation(wayHome: String?, onWayHomeShown: () -> Unit) {
    val diary = mysteryTripApp().diary
    var ready by remember { mutableStateOf(diary.isOpen) }
    LaunchedEffect(Unit) {
        diary.open()
        ready = true
    }
    if (ready) Screens(diary.code, wayHome, onWayHomeShown)
}

@Composable
private fun Screens(tripCode: String?, wayHome: String?, onWayHomeShown: () -> Unit) {
    val app = mysteryTripApp()
    val scope = rememberCoroutineScope()
    val nav = rememberNavController()
    // The first screen has to stay the same when Android brings the app back.
    val goingOn by rememberSaveable { mutableStateOf(tripCode) }
    val leaveTrip: () -> Unit = {
        app.returnAlert.forget()
        nav.startOver(Start)
        scope.launch { app.diary.clear() }
    }

    NavHost(nav, startDestination = goingOn?.let(::Trip) ?: Start) {
        composable<Start> {
            SecretTheme(Night) { StartScreen(onNext = { nav.navigate(Generating) }) }
        }
        composable<Generating> {
            // Going back from the courses returns to the form, not to the waiting screen.
            SecretTheme(Night) { GeneratingScreen(onDone = { nav.replace(Generating, with = Courses) }, onGiveUp = { nav.popBackStack() }) }
        }
        composable<Courses> {
            // Once the trip has begun there is no way back to choosing.
            SecretTheme(Night) { CoursesScreen(onBack = { nav.popBackStack() }, onLeave = { nav.startOver(Trip(it)) }) }
        }
        composable<Trip> { entry ->
            val code = entry.toRoute<Trip>().code
            // The trip chooses night or day itself.
            TripScreen(
                code,
                onWayHome = { nav.navigate(Return(code)) { launchSingleTop = true } },
                onFinished = { nav.startOver(Return(code)) },
                onGone = leaveTrip,
            )
        }
        composable<Return> { entry ->
            val code = entry.toRoute<Return>().code
            val back = if (nav.previousBackStackEntry == null) null else ({ nav.popBackStack(); Unit })
            SecretTheme(Night) {
                ReturnScreen(code, onBack = back, onFinished = { nav.startOver(Summary(code)) }, onGone = leaveTrip)
            }
        }
        composable<Summary> { entry ->
            SecretTheme(Day) { SummaryScreen(entry.toRoute<Summary>().code, onNext = leaveTrip) }
        }
    }

    LaunchedEffect(wayHome) {
        if (wayHome == null) return@LaunchedEffect
        val here = nav.currentBackStackEntry?.destination
        if (here?.hasRoute<Return>() != true) {
            // The app may have been closed since. Going back has to lead to the trip either way.
            if (here?.hasRoute<Trip>() != true) nav.startOver(Trip(wayHome))
            nav.navigate(Return(wayHome))
        }
        onWayHomeShown()
    }
}

/** Goes to [with] and forgets [screen] and everything opened after it. */
private fun NavHostController.replace(screen: Any, with: Any) {
    navigate(with) {
        popUpTo(screen) { inclusive = true }
        launchSingleTop = true
    }
}

/** Goes to [screen] with nothing to come back to. */
private fun NavHostController.startOver(screen: Any) {
    navigate(screen) {
        popUpTo(graph.id) { inclusive = true }
        launchSingleTop = true
    }
}
