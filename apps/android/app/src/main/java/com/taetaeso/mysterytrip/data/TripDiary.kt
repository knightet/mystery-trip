package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.model.CourseCard

/** What the summary shows but the server does not keep. It never leaves this phone. */
class TripDiary {

    /** The course as it was offered. Null when the app was closed since. */
    var course: CourseCard? = null
        private set

    private val written = sortedMapOf<Int, String>()

    /** Lines written for the note and game missions, by stop. */
    val notes: Map<Int, String> get() = written

    fun begin(course: CourseCard) {
        this.course = course
        written.clear()
    }

    fun note(seq: Int, text: String) {
        written[seq] = text
    }
}
