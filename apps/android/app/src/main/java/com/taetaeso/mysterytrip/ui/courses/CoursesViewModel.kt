package com.taetaeso.mysterytrip.ui.courses

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.data.BaseMemory
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import kotlinx.coroutines.launch

class CoursesViewModel(
    private val planner: CoursePlanner,
    private val api: TripApi,
    private val diary: TripDiary,
    private val bases: BaseMemory = BaseMemory(),
) : ViewModel() {

    enum class Work { NONE, REDRAWING, LEAVING }

    /** Null when Android closed the app in between: the courses are gone and have to be asked for again. */
    var offer by mutableStateOf(planner.offer)
        private set
    var redrawsLeft by mutableIntStateOf(planner.redrawsLeft)
        private set

    /** Hats looked into so far, by position. Looking is free; only [leave] decides. */
    var seen by mutableStateOf(emptySet<Int>())
        private set
    var shown by mutableStateOf<Int?>(null)
        private set
    var work by mutableStateOf(Work.NONE)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set

    /** Set once the trip exists. */
    var tripCode by mutableStateOf<String?>(null)
        private set

    fun show(hat: Int) {
        if (work != Work.NONE) return
        failure = null
        seen = seen + hat
        shown = hat
    }

    /** False while the trip is being made: then the course stays open. */
    fun hide(): Boolean {
        if (work == Work.LEAVING) return false
        shown = null
        failure = null
        return true
    }

    fun redraw(lang: String) = working(Work.REDRAWING) {
        planner.generate(lang)
        offer = planner.offer
        redrawsLeft = planner.redrawsLeft
        seen = emptySet()
    }

    fun leave() {
        val offer = offer ?: return
        val card = shown?.let(offer.cards::get) ?: return
        working(Work.LEAVING) {
            val created = api.createTrip(TripCreateRequest(offer.generationId, card.index, offer.revealMode))
            bases.keep(created.shareCode, planner.start, planner.end)
            diary.begin(created.shareCode, card, checkNotNull(planner.wish), created.trip.steps.size)
            tripCode = created.shareCode
        }
    }

    private fun working(kind: Work, ask: suspend () -> Unit) {
        if (work != Work.NONE) return
        work = kind
        failure = null
        viewModelScope.launch {
            failure = attempt(ask)
            work = Work.NONE
        }
    }
}
