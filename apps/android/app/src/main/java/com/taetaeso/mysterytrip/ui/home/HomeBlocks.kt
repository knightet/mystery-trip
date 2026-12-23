package com.taetaeso.mysterytrip.ui.home

/** The upper part of the home screen: the ways to the two lists of trips, then the way into a new one. */
internal sealed interface HomeBlock {
    data class GoingOn(val count: Int) : HomeBlock
    data class Planned(val count: Int) : HomeBlock
    data object Start : HomeBlock
}

/** From top to bottom. Every one is there whether or not there is a trip. */
internal fun homeBlocks(goingOn: Int, planned: Int): List<HomeBlock> =
    listOf(HomeBlock.GoingOn(goingOn), HomeBlock.Planned(planned), HomeBlock.Start)
