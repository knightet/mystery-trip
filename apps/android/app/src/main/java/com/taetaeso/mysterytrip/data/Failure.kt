package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import kotlinx.coroutines.CancellationException
import java.io.IOException
import java.net.SocketTimeoutException

/**
 * Something asked of the server went wrong.
 *
 * @param error what the server said, null when it did not say anything we understand
 * @param offline the server could not be reached at all
 */
data class Failure(val error: ApiError? = null, val offline: Boolean = false) {

    /** The server does not know the trip (any more). Asking again will not help. */
    val tripGone: Boolean get() = error?.code == "TRIP_NOT_FOUND"

    /** The trip is further along than this phone knows, as when an answer of the server got lost on the way. */
    val behind: Boolean get() = error?.code in setOf("STEP_ALREADY_DONE", "STEP_LOCKED", "TRIP_FINISHED")
}

/** Runs [ask] and returns what went wrong, or null when it went well. */
suspend fun attempt(ask: suspend () -> Unit): Failure? =
    try {
        ask()
        null
    } catch (e: CancellationException) {
        throw e
    } catch (e: ApiException) {
        Failure(e.error)
    } catch (_: SocketTimeoutException) {
        Failure()
    } catch (_: IOException) {
        Failure(offline = true)
    } catch (_: Exception) {
        Failure()
    }
