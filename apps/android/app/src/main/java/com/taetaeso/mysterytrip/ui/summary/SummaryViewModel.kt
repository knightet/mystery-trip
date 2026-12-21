package com.taetaeso.mysterytrip.ui.summary

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlinx.coroutines.launch

class SummaryViewModel(private val api: TripApi, private val code: String) : ViewModel() {

    var summary by mutableStateOf<TripSummary?>(null)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set

    init {
        load()
    }

    fun load() {
        failure = null
        viewModelScope.launch { failure = attempt { summary = api.getTripSummary(code) } }
    }
}

/** Places the traveller really was at; a place passed by has no arrival time. */
val TripSummary.visited: Int
    get() = steps.count { it.arrivedAt != null }

/** Every place seen: that earns the badge of the region. */
val TripSummary.complete: Boolean
    get() = visited == steps.size
