package com.taetaeso.mysterytrip.ui.generating

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.taetaeso.mysterytrip.data.ApiException
import com.taetaeso.mysterytrip.data.CoursePlanner
import com.taetaeso.mysterytrip.data.model.ApiError
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.time.Duration.Companion.seconds

/** Starts asking as soon as the screen opens. Leaving the screen gives up. */
class GeneratingViewModel(private val planner: CoursePlanner, private val lang: String) : ViewModel() {

    sealed interface State {
        /** The server reports no progress, so [stage] only follows the time that has passed. */
        data class Working(val stage: Stage) : State

        /** [error] is what the server said, null when it could not be reached at all. */
        data class Failed(val error: ApiError?) : State
        data object Done : State

        /** Android closed the app in between, and the wish is gone. */
        data object NothingToDo : State
    }

    enum class Stage { PICKING, CHECKING, ALMOST }

    var state by mutableStateOf<State>(State.Working(Stage.PICKING))
        private set

    init {
        if (planner.hasWish) generate() else state = State.NothingToDo
    }

    fun generate() {
        state = State.Working(Stage.PICKING)
        viewModelScope.launch {
            val clock = launch {
                delay(CHECKING_AFTER)
                state = State.Working(Stage.CHECKING)
                delay(ALMOST_AFTER - CHECKING_AFTER)
                state = State.Working(Stage.ALMOST)
            }
            val result = try {
                planner.generate(lang)
                State.Done
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                State.Failed(e.error)
            } catch (_: Exception) {
                State.Failed(null)
            }
            clock.cancel()
            state = result
        }
    }

    private companion object {
        val CHECKING_AFTER = 2.seconds
        val ALMOST_AFTER = 15.seconds
    }
}
