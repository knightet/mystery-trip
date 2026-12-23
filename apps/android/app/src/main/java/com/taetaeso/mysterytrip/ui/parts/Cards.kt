package com.taetaeso.mysterytrip.ui.parts

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

@Composable
fun PlainCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val colors = SecretTheme.colors
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.card,
        contentColor = colors.text,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
    }
}

/**
 * A stop not reached yet. Mostly the server sends only its order.
 * @param name only in a trip that shows its places from the start. Then it is no secret
 */
@Composable
fun LockedCard(seq: Int, modifier: Modifier = Modifier, name: String? = null) = Locked(
    if (name == null) stringResource(R.string.step_locked, seq) else stringResource(R.string.step_planned, seq, name),
    secret = name == null,
    modifier,
)

/** Several stops not reached yet, about which there is nothing to say but how many they are. */
@Composable
fun LockedCards(count: Int) = Locked(stringResource(R.string.steps_locked, count), secret = true)

@Composable
private fun Locked(text: String, secret: Boolean, modifier: Modifier = Modifier) {
    val colors = SecretTheme.colors
    Surface(
        modifier = modifier
            .fillMaxWidth()
            .semantics(mergeDescendants = true) {},
        shape = RoundedCornerShape(20.dp),
        color = colors.quiet,
        contentColor = colors.textSoft,
    ) {
        Row(
            Modifier.padding(16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (secret) Icon(painterResource(R.drawable.ic_lock), contentDescription = null, modifier = Modifier.size(20.dp))
            Text(text, style = Lettering.cardTitle)
        }
    }
}
