package com.taetaeso.mysterytrip.ui.home

import com.taetaeso.mysterytrip.data.TripDiary.OpenTrip
import java.time.LocalDate

/**
 * The upper part of the home screen. Both groups of trips are always there: without a trip a group says so
 * instead of disappearing.
 */
internal sealed interface HomeBlock {
    data class GoingOn(val trips: List<OpenTrip>) : HomeBlock
    data object NothingToday : HomeBlock
    data object Start : HomeBlock
    data class Planned(val days: Map<LocalDate, List<OpenTrip>>) : HomeBlock
    data object NothingPlanned : HomeBlock
}

/** From top to bottom. */
internal fun homeBlocks(goingOn: List<OpenTrip>, planned: Map<LocalDate, List<OpenTrip>>): List<HomeBlock> = listOf(
    if (goingOn.isEmpty()) HomeBlock.NothingToday else HomeBlock.GoingOn(goingOn),
    HomeBlock.Start,
    if (planned.isEmpty()) HomeBlock.NothingPlanned else HomeBlock.Planned(planned),
)
