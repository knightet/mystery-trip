package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R

/**
 * Back to the home screen, in the top left corner where other screens have their back button. The trip goes on:
 * the home screen offers to continue it.
 */
@Composable
fun HomeButton(onHome: () -> Unit, modifier: Modifier = Modifier) =
    RoundButton(R.drawable.ic_home, stringResource(R.string.home), onHome, modifier, shadow = 2.dp)
