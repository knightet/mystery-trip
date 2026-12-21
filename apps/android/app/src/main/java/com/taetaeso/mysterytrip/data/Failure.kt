package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.ApiError
import kotlinx.coroutines.CancellationException

/** Something asked of the server went wrong. [error] is what it said, null when it could not be reached. */
data class Failure(val error: ApiError?)

/** Runs [ask] and returns what went wrong, or null when it went well. */
suspend fun attempt(ask: suspend () -> Unit): Failure? =
    try {
        ask()
        null
    } catch (e: CancellationException) {
        throw e
    } catch (e: ApiException) {
        Failure(e.error)
    } catch (_: Exception) {
        Failure(null)
    }
