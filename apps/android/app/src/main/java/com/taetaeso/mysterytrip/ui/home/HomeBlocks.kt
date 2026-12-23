package com.taetaeso.mysterytrip.ui.home

import com.taetaeso.mysterytrip.data.TripDiary.OpenTrip

/** The upper part of the home screen: the way into a new trip, the trips to go on with, and the way to the later ones. */
internal sealed interface HomeBlock {
    data object Start : HomeBlock
    data class GoingOn(val trips: List<OpenTrip>) : HomeBlock
    data object NothingToday : HomeBlock
    data class Planned(val count: Int) : HomeBlock
}

/** From top to bottom. Each group is there whether or not there is a trip. */
internal fun homeBlocks(goingOn: List<OpenTrip>, planned: Int): List<HomeBlock> = listOf(
    HomeBlock.Start,
    if (goingOn.isEmpty()) HomeBlock.NothingToday else HomeBlock.GoingOn(goingOn),
    HomeBlock.Planned(planned),
)
