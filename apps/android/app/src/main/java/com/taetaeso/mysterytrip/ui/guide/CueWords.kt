package com.taetaeso.mysterytrip.ui.guide

import androidx.annotation.DrawableRes
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.trip.icon
import com.taetaeso.mysterytrip.ui.trip.name
import kotlin.math.roundToInt

/**
 * The voice says [headline] and [detail]. The screen shows the same in pieces to be read at a glance.
 *
 * @param headline what to do
 * @param detail what comes after it, or more about it
 * @param distance until then, in large letters
 * @param action what to do, without the distance
 * @param next what comes after it, below
 */
class CueWords(
    val headline: String,
    val detail: String?,
    val distance: String? = null,
    val action: String = headline,
    val next: String? = detail,
) {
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
            else -> side.icon
        }
        is Cue.WalkToStop -> R.drawable.ic_walk
        is Cue.Finish -> R.drawable.ic_flag
        is Cue.Board -> ride.mode.icon
        is Cue.Ride -> ride.mode.icon
        is Cue.GetOff -> ride.mode.icon
    }

/** Beside what comes after. Null when the words are only more about the same thing. */
@get:DrawableRes
val Cue.nextIcon: Int?
    get() = when (this) {
        is Cue.Turn -> side.icon.takeIf { near == Near.LATER }
        is Cue.WalkToStop -> ride.mode.icon
        else -> null
    }

@get:DrawableRes
private val Side.icon: Int
    get() = when (this) {
        Side.LEFT -> R.drawable.ic_turn_left
        Side.RIGHT -> R.drawable.ic_turn_right
        Side.BACK -> R.drawable.ic_turn_back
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
            Near.SOON -> CueWords(stringResource(R.string.guide_in, far(metres), turn), null, far(metres), turn.replaceFirstChar(Char::uppercase))
            Near.LATER -> CueWords(
                stringResource(R.string.guide_straight, far(metres)), stringResource(R.string.guide_then, turn), far(metres), stringResource(R.string.guide_go_straight),
            )
        }
    }
    is Cue.WalkToStop -> CueWords(
        stringResource(R.string.guide_to_stop, far(metres)),
        ride.boardStop?.let { stringResource(R.string.guide_board_at, it, ride.name()) } ?: stringResource(R.string.guide_board, ride.name()),
        far(metres),
        stringResource(R.string.guide_walk_to_stop),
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
        far(metres),
        next = stringResource(R.string.guide_off_after),
    )
    is Cue.GetOff -> CueWords(stringResource(R.string.guide_get_off), stringResource(R.string.guide_until_off, far(metres)), far(metres), next = null)
    is Cue.Finish ->
        if (near == Near.NOW) CueWords(stringResource(R.string.guide_there), stringResource(R.string.guide_there_detail))
        else CueWords(stringResource(R.string.guide_to_end, end, far(metres)), null, far(metres), stringResource(R.string.guide_until_end, end))
}

/** Rounded, as nobody can tell 137 metres from 140. */
@Composable
fun far(metres: Int): String =
    if (metres >= 1000) stringResource(R.string.guide_km, (metres / 100.0).roundToInt() / 10.0)
    else stringResource(R.string.guide_m, (metres / 10.0).roundToInt() * 10)
