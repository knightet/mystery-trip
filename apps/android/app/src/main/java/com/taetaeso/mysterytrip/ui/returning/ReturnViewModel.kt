package com.taetaeso.mysterytrip.ui.returning

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStatus
import kotlinx.coroutines.launch

class ReturnViewModel(private val api: TripApi, private val alert: ReturnAlert, private val code: String) : ViewModel() {

    var trip by mutableStateOf<TripPublic?>(null)
        private set
    var working by mutableStateOf(false)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set
    var over by mutableStateOf(false)
        private set

    init {
        load()
    }

    fun load() = asking { trip = api.getTrip(code) }

    /**
     * Ends the trip here. The server shows the summary only when every step is over,
     * so whatever is left is passed by first.
     */
    fun finish() = asking {
        var now = api.getTrip(code)
        repeat(now.steps.size) {
            if (now.status != TripStatus.FINISHED) now = api.advanceTrip(code)
        }
        trip = now
        alert.forget()
        over = true
    }

    private fun asking(ask: suspend () -> Unit) {
        if (working) return
        working = true
        failure = null
        viewModelScope.launch {
            failure = attempt(ask)
            working = false
        }
    }
}
