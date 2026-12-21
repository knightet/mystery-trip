package com.taetaeso.mysterytrip.ui.start

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripWish
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.nowInSeoul
import kotlinx.coroutines.launch
import java.time.Clock
import java.time.LocalDate

class StartViewModel(private val clock: Clock, private val planner: CoursePlanner, api: TripApi) : ViewModel() {

    init {
        // The server goes to sleep when nobody calls. This wakes it while the form is being filled in.
        viewModelScope.launch { attempt { api.getHealth() } }
    }

    var wish by mutableStateOf(TripWish.startingFrom(clock.nowInSeoul()))
        private set

    /** Shown under the times and the people; the button stays off while there is one. */
    var problem by mutableStateOf<TripWish.Problem?>(null)
        private set

    val today: LocalDate get() = clock.nowInSeoul().toLocalDate()

    fun change(edit: TripWish.() -> TripWish) {
        wish = wish.edit()
        problem = wish.problem(clock.nowInSeoul())
    }

    /** Hands the wish over. False when it cannot be sent, for example because time has moved on. */
    fun submit(): Boolean {
        problem = wish.problem(clock.nowInSeoul())
        if (problem != null) return false
        planner.begin(wish)
        return true
    }
}
