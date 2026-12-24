package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.GenerateResponse
import kotlin.random.Random

/** Carries the wish and the courses made for it from one planning screen to the next. */
class CoursePlanner(private val api: TripApi) {

    /** What the courses on offer were asked for with. Null until [begin]. */
    var wish: TripWish? = null
        private set

    /** The courses last received, null until there are any. */
    var offer: GenerateResponse? = null
        private set

    var redrawsLeft = REDRAWS
        private set

    fun begin(wish: TripWish) {
        this.wish = wish
        offer = null
        redrawsLeft = REDRAWS
    }

    /**
     * Asks for three courses. Asking again for the same wish is a redraw: it sends a new seed
     * and which courses were just shown, and uses up a redraw only when new courses arrive. Until then the old ones stay.
     */
    suspend fun generate(lang: String) {
        val wish = checkNotNull(wish) { "begin() comes first" }
        val shown = offer?.generationId
        val seed = if (shown != null) Random.nextInt(0, Int.MAX_VALUE) else null
        offer = api.generateCourses(wish.toRequest(lang, seed, redrawOf = shown))
        if (shown != null) redrawsLeft--
    }

    val hasWish: Boolean get() = wish != null

    val start: Base get() = wish?.start ?: Base.Usual
    val end: Base get() = wish?.end ?: start

    private companion object {
        const val REDRAWS = 3
    }
}
