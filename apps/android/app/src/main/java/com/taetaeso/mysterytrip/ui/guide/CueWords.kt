package com.taetaeso.mysterytrip.ui.guide

import androidx.annotation.DrawableRes
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.trip.name
import kotlin.math.roundToInt

/** @param headline what to do. @param detail what comes after it, or more about it */
class CueWords(val headline: String, val detail: String?) {
    val spoken: String get() = listOfNotNull(headline, detail).joinToString(". ")
}

/** How soon the next turn is. Each is worth saying once. */
enum class Near { LATER, SOON, NOW }

val Cue.near: Near
    get() = when {
        metres <= 30 -> Near.NOW
        metres <= 120 -> Near.SOON
        else -> Near.LATER
    }

/** Changes whenever there is something new to say, and not with every metre. */
val Cue.moment: String
    get() = when (this) {
        is Cue.Turn -> "turn $number $near"
        is Cue.WalkToStop -> "walk ${ride.boardStop} ${near == Near.NOW}"
        is Cue.Board -> "board ${ride.boardStop} ${ride.line}"
        is Cue.Ride -> "ride ${ride.boardStop} ${ride.line}"
        is Cue.GetOff -> "off ${ride.boardStop} ${ride.line}"
        is Cue.Finish -> "finish ${near == Near.NOW}"
    }

@get:DrawableRes
val Cue.icon: Int
    get() = when (this) {
        is Cue.Turn -> when {
            near == Near.LATER -> R.drawable.ic_ahead
            side == Side.LEFT -> R.drawable.ic_turn_left
            side == Side.RIGHT -> R.drawable.ic_turn_right
            else -> R.drawable.ic_turn_back
        }
        is Cue.WalkToStop, is Cue.Finish -> R.drawable.ic_ahead
        is Cue.Board, is Cue.Ride, is Cue.GetOff -> R.drawable.ic_ride
    }

/** @param end what to call the end of the way: never by its name while that is a secret */
@Composable
fun Cue.words(end: String): CueWords = when (this) {
    is Cue.Turn -> {
        val turn = stringResource(
            when (side) {
                Side.LEFT -> R.string.guide_left
                Side.RIGHT -> R.string.guide_right
                Side.BACK -> R.string.guide_back
            },
        )
        when (near) {
            Near.NOW -> CueWords(turn.replaceFirstChar(Char::uppercase), null)
            Near.SOON -> CueWords(stringResource(R.string.guide_in, far(metres), turn), null)
            Near.LATER -> CueWords(stringResource(R.string.guide_straight, far(metres)), stringResource(R.string.guide_then, turn))
        }
    }
    is Cue.WalkToStop -> CueWords(
        stringResource(R.string.guide_to_stop, far(metres)),
        ride.boardStop?.let { stringResource(R.string.guide_board_at, it, ride.name()) } ?: stringResource(R.string.guide_board, ride.name()),
    )
    is Cue.Board -> CueWords(
        stringResource(R.string.guide_board, ride.name()),
        listOfNotNull(
            ride.boardStop,
            ride.stops?.let { stringResource(R.string.guide_stops, it) },
            ride.headwayMin?.let { stringResource(R.string.route_headway, it) },
        ).joinToString(" · ").ifEmpty { null },
    )
    is Cue.Ride -> CueWords(
        stringResource(R.string.guide_riding, ride.name()),
        stringResource(R.string.guide_until_off, far(metres)),
    )
    is Cue.GetOff -> CueWords(stringResource(R.string.guide_get_off), stringResource(R.string.guide_until_off, far(metres)))
    is Cue.Finish ->
        if (near == Near.NOW) CueWords(stringResource(R.string.guide_there), stringResource(R.string.guide_there_detail))
        else CueWords(stringResource(R.string.guide_to_end, end, far(metres)), null)
}

/** Rounded, as nobody can tell 137 metres from 140. */
@Composable
fun far(metres: Int): String =
    if (metres >= 1000) stringResource(R.string.guide_km, (metres / 100.0).roundToInt() / 10.0)
    else stringResource(R.string.guide_m, (metres / 10.0).roundToInt() * 10)
