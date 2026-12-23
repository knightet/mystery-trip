package com.taetaeso.mysterytrip.data

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.taetaeso.mysterytrip.data.model.StepRoute

/**
 * The ways of the trip going on, as the server told them, so that the last screen can still draw them: the server
 * tells the way to a place only until the traveller is there.
 *
 * Only in memory and only for one trip, as nobody may store what Kakao answers. Once the app is closed they are gone.
 */
class WayMemory {

    private var kept by mutableStateOf<Pair<String, Map<Int, StepRoute>>?>(null)

    /** The way to each step it is known for, by order. */
    operator fun get(code: String): Map<Int, StepRoute> = kept?.takeIf { it.first == code }?.second.orEmpty()

    fun add(code: String, seq: Int, way: StepRoute) {
        kept = code to get(code) + (seq to way)
    }

    /** Forgets the way to step [seq] and to every later one: other places may be there now. */
    fun forgetFrom(code: String, seq: Int) {
        if (kept?.first == code) kept = code to get(code).filterKeys { it < seq }
    }

    fun forget(code: String) {
        if (kept?.first == code) kept = null
    }
}
