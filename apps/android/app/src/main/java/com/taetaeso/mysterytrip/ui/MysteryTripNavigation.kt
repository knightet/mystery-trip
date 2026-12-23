package com.taetaeso.mysterytrip.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.lookAfterTrips
import com.taetaeso.mysterytrip.data.nowInSeoul
import com.taetaeso.mysterytrip.data.removeTrip
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.courses.CoursesScreen
import com.taetaeso.mysterytrip.ui.generating.GeneratingScreen
import com.taetaeso.mysterytrip.ui.home.BookingGuideScreen
import com.taetaeso.mysterytrip.ui.home.GoingOnScreen
import com.taetaeso.mysterytrip.ui.home.HomeScreen
import com.taetaeso.mysterytrip.ui.home.PlannedScreen
import com.taetaeso.mysterytrip.ui.returning.ReturnScreen
import com.taetaeso.mysterytrip.ui.start.StartScreen
import com.taetaeso.mysterytrip.ui.summary.SummaryScreen
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.TripScreen
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable

@Serializable data object Home
@Serializable data object Start
@Serializable data object Booking
@Serializable data object GoingOnList
@Serializable data object PlannedList
@Serializable data object Generating
@Serializable data object Courses
@Serializable data class Trip(val code: String)
@Serializable data class Return(val code: String)
@Serializable data class Summary(val code: String)

/** Opens the diary first: the home screen shows the trip that was going on when the app was closed. */
@Composable
fun MysteryTripNavigation(wayHome: String?, onWayHomeShown: () -> Unit) {
    val diary = mysteryTripApp().diary
    var ready by remember { mutableStateOf(diary.isOpen) }
    LaunchedEffect(Unit) {
        diary.open()
        ready = true
    }
    if (ready) Screens(diary, wayHome, onWayHomeShown)
}

@Composable
private fun Screens(diary: TripDiary, wayHome: String?, onWayHomeShown: () -> Unit) {
    val app = mysteryTripApp()
    val scope = rememberCoroutineScope()
    val nav = rememberNavController()
    val goHome: () -> Unit = { nav.popBackStack(Home, inclusive = false) }
    // Takes one trip off this phone. Other trips and their notes stay.
    val drop: (String) -> Unit = { code ->
        app.ways.forget(code)
        app.bases.forget(code)
        scope.launch { removeTrip(code, diary, app.returnAlert, app.tripApi) }
    }
    // The server no longer knows this trip.
    val loseTrip: (String) -> Unit = { code ->
        drop(code)
        goHome()
    }

    val start: () -> Unit = { nav.navigate(Start) { launchSingleTop = true } }
    // Opened on top of a list, so that going back returns to it.
    val openFromList: (String) -> Unit = { nav.navigate(Trip(it)) { launchSingleTop = true } }

    NavHost(nav, startDestination = Home) {
        composable<Home> {
            // The cards of the trips are a screen further on, so the alarms are seen to here.
            val kept = diary.trips.map { it.code }
            LaunchedEffect(kept) {
                scope.launch {
                    lookAfterTrips(app.clock.nowInSeoul().toLocalDate(), diary, app.returnAlert, app.tripApi)
                }
            }
            SecretTheme(Night) {
                HomeScreen(
                    onStart = start,
                    onGoingOn = { nav.navigate(GoingOnList) { launchSingleTop = true } },
                    onPlanned = { nav.navigate(PlannedList) { launchSingleTop = true } },
                    onRemember = { nav.openFromHome(Summary(it)) },
                    onBooking = { nav.navigate(Booking) { launchSingleTop = true } },
                )
            }
        }
        composable<GoingOnList> {
            SecretTheme(Night) { GoingOnScreen(onBack = { nav.popBackStack() }, start, openFromList, drop) }
        }
        composable<PlannedList> {
            SecretTheme(Night) { PlannedScreen(onBack = { nav.popBackStack() }, start, openFromList, drop) }
        }
        composable<Booking> {
            SecretTheme(Night) { BookingGuideScreen(onBack = { nav.popBackStack() }) }
        }
        composable<Start> {
            SecretTheme(Night) { StartScreen(onBack = goHome, onNext = { nav.navigate(Generating) }) }
        }
        composable<Generating> {
            // Going back from the courses returns to the form, not to the waiting screen.
            SecretTheme(Night) { GeneratingScreen(onDone = { nav.replace(Generating, with = Courses) }, onGiveUp = { nav.popBackStack() }) }
        }
        composable<Courses> {
            // Once the trip has begun there is no way back to choosing.
            SecretTheme(Night) { CoursesScreen(onBack = { nav.popBackStack() }, onLeave = { nav.openFromHome(Trip(it)) }) }
        }
        composable<Trip> { entry ->
            val code = entry.toRoute<Trip>().code
            // The trip chooses night or day itself.
            TripScreen(
                code,
                onWayHome = { nav.navigate(Return(code)) { launchSingleTop = true } },
                onFinished = { nav.replace(Trip(code), with = Return(code)) },
                onGone = { loseTrip(code) },
                onHome = goHome,
            )
        }
        composable<Return> { entry ->
            val code = entry.toRoute<Return>().code
            SecretTheme(Night) {
                ReturnScreen(
                    code,
                    onBack = { nav.popBackStack() },
                    onFinished = { nav.openFromHome(Summary(code)) },
                    onGone = { loseTrip(code) },
                )
            }
        }
        composable<Summary> { entry ->
            val code = entry.toRoute<Summary>().code
            SecretTheme(Day) { SummaryScreen(code, onNext = { loseTrip(code) }) }
        }
    }

    LaunchedEffect(wayHome) {
        if (wayHome == null) return@LaunchedEffect
        val entry = nav.currentBackStackEntry
        val here = entry?.destination
        // The screens on show may be those of another trip.
        if (here?.hasRoute<Return>() != true || entry.toRoute<Return>().code != wayHome) {
            // The app may have been closed since. Going back has to lead to the trip either way.
            if (here?.hasRoute<Trip>() != true || entry.toRoute<Trip>().code != wayHome) nav.openFromHome(Trip(wayHome))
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

/** Goes to [screen] with only the home screen to come back to. */
private fun NavHostController.openFromHome(screen: Any) {
    navigate(screen) {
        popUpTo(Home)
        launchSingleTop = true
    }
}
