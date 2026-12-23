package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.ChatRole
import com.taetaeso.mysterytrip.data.model.ChatTurn
import com.taetaeso.mysterytrip.data.model.TripChange
import com.taetaeso.mysterytrip.data.model.TripChatRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** The talk about changing the plan. It is written nowhere, and gone once the sheet closes. */
class ChangeViewModel(private val api: TripApi, private val code: String) : ViewModel() {

    data class Line(val role: ChatRole, val text: String, val proposal: TripChange? = null)

    enum class Work { NONE, ASKING, CHANGING }

    var lines by mutableStateOf(emptyList<Line>())
        private set

    /** What is being written. */
    var words by mutableStateOf("")
        private set
    var work by mutableStateOf(Work.NONE)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set

    /** The only proposal that can still be taken: the last one, until it is turned down or out of date. */
    var open by mutableStateOf<TripChange?>(null)
        private set
    private var asking: Job? = null

    fun write(text: String) {
        words = text.take(TripChatRequest.MAX_CHARS)
    }

    /**
     * What could not be sent goes back to where it was written.
     *
     * @param lang the language on the screen, to be answered in
     */
    fun send(lang: String, text: String = words) {
        val message = text.trim().take(TripChatRequest.MAX_CHARS)
        if (work != Work.NONE || message.isEmpty()) return
        val before = lines
        val written = words
        val history = before.takeLast(TripChatRequest.MAX_TURNS)
            .map { ChatTurn(it.role, it.text.take(TripChatRequest.MAX_CHARS)) }
        work = Work.ASKING
        failure = null
        words = ""
        lines = before + Line(ChatRole.USER, message)
        asking = viewModelScope.launch {
            failure = attempt {
                val answer = api.chatTrip(code, TripChatRequest(message, history, lang))
                lines = lines + Line(ChatRole.GUIDE, answer.message, answer.proposal)
                answer.proposal?.let { open = it }
            }
            if (failure != null) {
                lines = before
                words = written.ifBlank { message }
            }
            work = Work.NONE
        }
    }

    fun turnDown() {
        open = null
    }

    /**
     * Takes the open proposal.
     *
     * @param onChanged gets the trip as it is now
     * @param onGone the trip is not what this phone thinks it is, so it has to be looked at again
     */
    fun take(onChanged: (TripPublic) -> Unit, onGone: () -> Unit) {
        val change = open ?: return
        if (work != Work.NONE) return
        work = Work.CHANGING
        failure = null
        viewModelScope.launch {
            var changed: TripPublic? = null
            failure = attempt { changed = api.applyTripChange(code, change.changeId) }
            work = Work.NONE
            changed?.let {
                clear()
                onChanged(it)
            }
            if (failure?.error?.code == "CHANGE_GONE") {
                open = null
                onGone()
            }
        }
    }

    /** Forgets the talk. A change already on its way is still made. */
    fun clear() {
        if (work == Work.ASKING) {
            asking?.cancel()
            work = Work.NONE
        }
        lines = emptyList()
        words = ""
        failure = null
        open = null
    }
}
