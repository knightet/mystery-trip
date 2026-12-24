package com.taetaeso.mysterytrip.ui.parts

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R

/** The server sends rides and terminals by their Korean name, which is the key here. */
private val rideModes = mapOf(
    "시외버스" to R.string.mode_intercity,
    "고속버스" to R.string.mode_express,
    "KTX·열차" to R.string.mode_train,
    "시내·광역버스" to R.string.mode_city_bus,
    "BRT" to R.string.mode_brt,
    "도시철도" to R.string.mode_subway,
)

private val terminals = mapOf(
    "대전역" to R.string.terminal_daejeon,
    "대전역동광장" to R.string.terminal_daejeon_east,
    "서대전역" to R.string.terminal_seodaejeon,
    "반석역" to R.string.terminal_banseok,
    "대전복합터미널" to R.string.terminal_daejeon_complex,
    "대전서남부터미널" to R.string.terminal_daejeon_seonambu,
    "공주종합버스터미널" to R.string.terminal_gongju,
    "부여시외버스터미널" to R.string.terminal_buyeo,
    "청주시외버스터미널" to R.string.terminal_cheongju,
    "금산터미널" to R.string.terminal_geumsan,
    "무주터미널" to R.string.terminal_muju,
    "강경역" to R.string.terminal_ganggyeong,
    "옥천역" to R.string.terminal_okcheon,
    "영동역" to R.string.terminal_yeongdong,
    "김제역" to R.string.terminal_gimje,
    "보령종합터미널" to R.string.terminal_boryeong,
    "예산종합터미널" to R.string.terminal_yesan,
    "정읍역" to R.string.terminal_jeongeup,
    "남원역" to R.string.terminal_namwon,
    "밀양역" to R.string.terminal_miryang,
    "제천역" to R.string.terminal_jecheon,
    "안동터미널" to R.string.terminal_andong,
    "통영종합버스터미널" to R.string.terminal_tongyeong,
    "서울역" to R.string.terminal_seoul,
    "용산역" to R.string.terminal_yongsan,
    "청량리역" to R.string.terminal_cheongnyangni,
    "서울남부터미널" to R.string.terminal_seoul_nambu,
    "동서울종합터미널" to R.string.terminal_dong_seoul,
    "세종고속시외버스터미널" to R.string.terminal_sejong,
    "논산시외버스터미널" to R.string.terminal_nonsan,
    "대천역" to R.string.terminal_daecheon,
    "예산역" to R.string.terminal_yesan_station,
    "안동역" to R.string.terminal_andong_station,
    "청주역" to R.string.terminal_cheongju_station,
    "인천종합터미널" to R.string.terminal_incheon,
    "수원역" to R.string.terminal_suwon,
    "평택역" to R.string.terminal_pyeongtaek,
    "양평역" to R.string.terminal_yangpyeong,
    "원주역" to R.string.terminal_wonju_station,
    "원주종합버스터미널" to R.string.terminal_wonju,
    "영월역" to R.string.terminal_yeongwol,
    "민둥산역" to R.string.terminal_mindungsan,
    "태백역" to R.string.terminal_taebaek,
    "유성복합터미널" to R.string.terminal_yuseong,
    "제천시외버스터미널" to R.string.terminal_jecheon_bus,
    "부산역" to R.string.terminal_busan,
    "동대구역" to R.string.terminal_dongdaegu,
    "구미역" to R.string.terminal_gumi,
    "창원중앙역" to R.string.terminal_changwon,
    "진주역" to R.string.terminal_jinju,
    "광주역" to R.string.terminal_gwangju,
    "목포역" to R.string.terminal_mokpo,
    "순천역" to R.string.terminal_suncheon,
    "여수엑스포역" to R.string.terminal_yeosu,
    "전주역" to R.string.terminal_jeonju,
    "익산역" to R.string.terminal_iksan,
    "군산역" to R.string.terminal_gunsan,
    "천안역" to R.string.terminal_cheonan,
    "충주역" to R.string.terminal_chungju,
    "단양역" to R.string.terminal_danyang,
    "영주역" to R.string.terminal_yeongju,
    "청도역" to R.string.terminal_cheongdo,
    "서천역" to R.string.terminal_seocheon,
    "장성역" to R.string.terminal_jangseong,
    "곡성역" to R.string.terminal_gokseong,
    "구례구역" to R.string.terminal_gurye,
    "임실역" to R.string.terminal_imsil,
    "함안역" to R.string.terminal_haman,
)

@StringRes
fun rideModeText(nameKo: String): Int? = rideModes[nameKo]

@StringRes
fun terminalText(nameKo: String): Int? = terminals[nameKo]

/** What runs on rails looks like it. Everything else is a bus. */
@DrawableRes
fun rideIcon(nameKo: String): Int = when (nameKo) {
    "KTX·열차" -> R.drawable.ic_train
    "도시철도" -> R.drawable.ic_subway
    else -> R.drawable.ic_bus
}

/** A name we do not know yet is shown the way the server sent it. */
@Composable
fun rideMode(nameKo: String): String = rideModeText(nameKo)?.let { stringResource(it) } ?: nameKo

@Composable
fun terminal(nameKo: String): String = terminalText(nameKo)?.let { stringResource(it) } ?: nameKo
