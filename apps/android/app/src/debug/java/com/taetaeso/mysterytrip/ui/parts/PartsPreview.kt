package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.Night
import com.taetaeso.mysterytrip.ui.theme.Palette
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import java.time.OffsetDateTime

@Preview(name = "Parts, night", locale = "ko")
@Composable
fun NightParts() = AllParts(Night)

@Preview(name = "Parts, day", locale = "en")
@Composable
fun DayParts() = AllParts(Day)

@Composable
private fun AllParts(palette: Palette) = SecretTheme(palette) {
    val leaveBy = OffsetDateTime.parse("2026-12-28T17:15:00+09:00")
    ScreenFrame(
        headline = "Headline",
        note = "Note",
        buttons = {
            SideButton("Side", {})
            MainButton("Main", {}, Modifier.weight(1f))
        },
    ) {
        LastRideBanner(leaveBy, urgent = false)
        LastRideBanner(leaveBy, urgent = true)
        StepBar(total = 4, finished = 1)
        KeywordTags(listOf("근대 골목·건축", "포토스팟", "분위기 카페"))
        PlainCard {
            Text("Card title", style = Lettering.cardTitle)
            FactChip("맛집·카페")
        }
        LockedCard(3)
        MainButton("Off", {}, enabled = false)
    }
}
