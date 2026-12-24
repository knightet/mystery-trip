package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle

/**
 * What stands between two pairs of asterisks in a text of the app is bold: the part to see at a glance. Such a text
 * always goes through here, or through [withoutMarks] where there is no bold.
 */
fun String.emphasized(): AnnotatedString = buildAnnotatedString {
    split(MARK).forEachIndexed { index, part ->
        if (index % 2 == 0) append(part) else withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(part) }
    }
}

fun String.withoutMarks(): String = replace(MARK, "")

private const val MARK = "**"
