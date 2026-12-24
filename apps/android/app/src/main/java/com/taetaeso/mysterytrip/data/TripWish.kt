package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.Intensity
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.Seoul
import java.time.Clock
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** What the traveller fills in on the first screen. Dates and times are in Korea. */
data class TripWish(
    val men: Int = 1,
    val women: Int = 1,
    val budget: Int = 40_000,
    val date: LocalDate,
    val departAt: LocalTime = DefaultDeparture,
    val returnAt: LocalTime = LocalTime.of(19, 0),
    val intensity: Intensity = Intensity.NORMAL,
    val revealMode: RevealMode = RevealMode.PARTIAL,
    val start: Base = Base.Usual,
    /** Null: back to where the trip started. */
    val end: Base? = null,
) {
    enum class Problem { NOBODY, ALREADY_PAST, RETURNS_BEFORE_LEAVING }

    /** The first thing that keeps this from being sent, or null. */
    fun problem(now: LocalDateTime): Problem? = when {
        men + women == 0 -> Problem.NOBODY
        returnAt <= departAt -> Problem.RETURNS_BEFORE_LEAVING
        date.atTime(departAt) < now -> Problem.ALREADY_PAST
        else -> null
    }

    fun toRequest(lang: String, seed: Int?, redrawOf: String? = null) = GenerateRequest(
        maleCount = men,
        femaleCount = women,
        budgetPerPerson = budget,
        tripDate = date.toString(),
        departAfter = date.atTime(departAt).atZone(Seoul).toOffsetDateTime(),
        returnBy = date.atTime(returnAt).atZone(Seoul).toOffsetDateTime(),
        intensity = intensity,
        revealMode = revealMode,
        seed = seed,
        lang = lang,
        startRegion = start.region,
        endRegion = (end ?: start).region,
        startPoint = start.spot,
        endPoint = (end ?: start).spot,
        redrawOf = redrawOf,
    )

    companion object {
        private val DefaultDeparture = LocalTime.of(9, 30)

        const val MAX_PER_GENDER = 10
        val Budgets = 10_000..100_000
        const val BUDGET_STEP = 5_000

        /** Today while the usual departure is still ahead, otherwise tomorrow. */
        fun startingFrom(now: LocalDateTime) =
            TripWish(date = now.toLocalDate().plusDays(if (now.toLocalTime() < DefaultDeparture) 0 else 1))
    }
}

fun Clock.nowInSeoul(): LocalDateTime = LocalDateTime.ofInstant(instant(), Seoul)
