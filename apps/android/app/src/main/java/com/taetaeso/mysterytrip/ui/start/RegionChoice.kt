package com.taetaeso.mysterytrip.ui.start

import androidx.annotation.StringRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/**
 * The part of the country a region is in, to keep a long list of regions short. Which regions there are is only up to
 * regions.json. One that is not named here is still shown, under [OTHER].
 */
internal enum class Area(@param:StringRes val label: Int, vararg val regions: String) {
    SEOUL(R.string.area_seoul, "서울"),
    GYEONGGI(R.string.area_gyeonggi, "인천", "수원", "평택", "양평"),
    GANGWON(R.string.area_gangwon, "원주", "영월", "정선", "태백"),
    CHUNGNAM(R.string.area_chungnam, "대전", "세종", "공주", "부여", "논산", "금산", "보령", "예산", "서천", "천안"),
    CHUNGBUK(R.string.area_chungbuk, "청주", "옥천", "영동", "제천", "단양", "충주"),
    JEONBUK(R.string.area_jeonbuk, "전주", "익산", "군산", "무주", "김제", "정읍", "남원", "임실"),
    JEONNAM(R.string.area_jeonnam, "광주", "목포", "순천", "여수", "장성", "곡성", "구례"),
    GYEONGSANG(R.string.area_gyeongsang, "부산", "대구", "구미", "안동", "영주", "청도", "밀양", "창원", "진주", "함안", "통영"),
    OTHER(R.string.area_other),
}

/** These regions by area, in the order of the areas. An area may still be empty, but [Area.OTHER] is then left out. */
internal fun List<String>.byArea(): Map<Area, List<String>> {
    val found = groupBy { name -> Area.entries.find { name in it.regions } ?: Area.OTHER }
    return Area.entries.associateWith { found[it].orEmpty() }.filter { (area, names) -> area != Area.OTHER || names.isNotEmpty() }
}

/** Chooses a region: first the part of the country, then the region in it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun RegionChoice(onPick: (String) -> Unit) {
    val catalog = mysteryTripApp().catalog
    val english = screenLanguage() == "en"
    var open by remember { mutableStateOf<Area?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        catalog.regionNames.byArea().forEach { (area, names) ->
            // Seoul is a region itself as long as it is not divided any further.
            if (area == Area.SEOUL && names.size == 1) {
                AreaRow(stringResource(area.label), note = null, open = null) { onPick(names.single()) }
            } else if (names.isEmpty()) {
                AreaRow(stringResource(area.label), stringResource(R.string.area_empty), open = null, enabled = false) {}
            } else {
                AreaRow(
                    stringResource(area.label),
                    names.joinToString { catalog.region(it, english) },
                    open = open == area,
                ) { open = area.takeIf { open != area } }
                if (open == area) {
                    FlowRow(
                        Modifier.padding(start = 8.dp, bottom = 4.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        names.forEach { SideButton(catalog.region(it, english), { onPick(it) }) }
                    }
                }
            }
        }
    }
}

/**
 * @param note what is inside, to find a region without opening every area
 * @param open whether the regions are shown below. Null when there is nothing to open
 */
@Composable
private fun AreaRow(label: String, note: String?, open: Boolean?, enabled: Boolean = true, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    val state = open?.let { stringResource(if (it) R.string.area_open else R.string.area_closed) }
    Surface(
        onClick = onClick,
        enabled = enabled,
        modifier = Modifier.semantics { if (state != null) stateDescription = state },
        shape = RoundedCornerShape(14.dp),
        color = if (open == true) colors.quiet else colors.card,
        contentColor = if (enabled) colors.text else colors.textOff,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(label, style = Lettering.cardTitle)
                if (note != null && open != true) {
                    Text(note, style = Lettering.note, color = if (enabled) colors.textSoft else colors.textOff, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            if (open != null) {
                Icon(
                    painterResource(if (open) R.drawable.ic_minus else R.drawable.ic_plus),
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                    tint = colors.accent,
                )
            }
        }
    }
}
