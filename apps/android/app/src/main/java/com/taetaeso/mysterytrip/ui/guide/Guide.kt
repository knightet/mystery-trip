package com.taetaeso.mysterytrip.ui.guide

import com.taetaeso.mysterytrip.location.Position

/** Where a guide leads: to the first ride out of Daejeon, or to the open step, whose name it does not know. */
enum class Goal { TERMINAL, PLACE }

/**
 * A traveller being led along [track].
 *
 * @param seq the step that was open when it began. The guide is over when that changes
 * @param askedAt where the way was asked from
 * @param strays how many times in a row the phone was seen beside the way
 * @param looks how often the phone was seen since the way was asked for
 * @param retries how many other ways were asked for since the traveller started
 */
data class Guide(
    val goal: Goal,
    val seq: Int,
    val track: Track,
    val askedAt: Position,
    val along: Double = 0.0,
    val strays: Int = 0,
    val looks: Int = 0,
    val retries: Int = 0,
) {
    val cue: Cue get() = track.cueAt(along)

    /** Which way to go from here, in degrees from north: the map turns so that it points up. */
    val facing: Double get() = track.facingAt(along)

    /**
     * Off the way for long enough to look for another one. Every search makes the next one wait longer: a bus on a
     * street of its own would otherwise use up the searches of everybody.
     */
    val isLost: Boolean get() = strays >= SURE && looks >= retries * PAUSE

    /** Another way is being asked for from [here]. Until it comes, or if it never does, this one goes on. */
    fun retry(here: Position) = copy(askedAt = here, strays = 0, looks = 0, retries = retries + 1)

    fun moved(here: Position): Guide {
        if (here.accuracy > VAGUE) return this
        val fix = track.locate(here, along) ?: return this
        // The way may begin a little beside where it was asked from. Asking again from the same spot is of no use.
        val gone = here.distanceTo(askedAt.lat, askedAt.lng) > ELSEWHERE
        if (gone && track.strayed(fix, here.accuracy)) return copy(strays = strays + 1, looks = looks + 1)
        return copy(along = fix.along, strays = 0, looks = looks + 1)
    }

    private companion object {
        const val SURE = 3
        const val PAUSE = 15
        const val VAGUE = 60
        const val ELSEWHERE = 50
    }
}
