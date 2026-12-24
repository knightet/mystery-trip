package com.taetaeso.mysterytrip.ui.courses

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.model.CardCost
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.won

/** What is paid on top of transport, which is all the budget is for: admission is known, food is not. */
@Composable
fun ExtraCost(cost: CardCost, menuHint: Boolean = false) = Column {
    val text = if (cost.admission > 0) stringResource(R.string.extra_cost, won(cost.admission)) else stringResource(R.string.extra_cost_free)
    PicturedText(text, R.drawable.ic_bag)
    if (menuHint) PicturedText(stringResource(R.string.extra_cost_menu), R.drawable.ic_find)
}
