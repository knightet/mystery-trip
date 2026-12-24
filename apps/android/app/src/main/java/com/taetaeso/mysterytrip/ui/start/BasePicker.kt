package com.taetaeso.mysterytrip.ui.start

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Base
import com.taetaeso.mysterytrip.data.Failure
import com.taetaeso.mysterytrip.data.TripApi
import com.taetaeso.mysterytrip.data.attempt
import com.taetaeso.mysterytrip.data.model.BasePlace
import com.taetaeso.mysterytrip.data.model.BasePlaces
import com.taetaeso.mysterytrip.data.model.DepartureRouteRequest
import com.taetaeso.mysterytrip.data.model.NearbyStart
import com.taetaeso.mysterytrip.mysteryTripApp
import com.taetaeso.mysterytrip.ui.parts.FactChip
import com.taetaeso.mysterytrip.ui.parts.FailureText
import com.taetaeso.mysterytrip.ui.parts.MainButton
import com.taetaeso.mysterytrip.ui.parts.Note
import com.taetaeso.mysterytrip.ui.parts.PicturedText
import com.taetaeso.mysterytrip.ui.parts.SideButton
import com.taetaeso.mysterytrip.ui.parts.screenLanguage
import com.taetaeso.mysterytrip.ui.parts.terminal
import com.taetaeso.mysterytrip.ui.theme.Lettering
import com.taetaeso.mysterytrip.ui.theme.SecretTheme
import com.taetaeso.mysterytrip.ui.trip.rememberLocate
import kotlinx.coroutines.launch

/** What to call [base] on a button: the place chosen, or else only its region. */
@Composable
fun baseName(base: Base): String {
    val region = mysteryTripApp().catalog.region(base.region, screenLanguage() == "en")
    val name = base.name ?: return region
    // An address says the region itself.
    return if (base.region in name) name else stringResource(R.string.base_named, name, region)
}

/** Looks places up for [BasePicker]. What was asked and what came back are gone when the picker closes. */
class BaseFinder(private val api: TripApi) : ViewModel() {
    var found by mutableStateOf<BasePlaces?>(null)
        private set
    var finding by mutableStateOf(false)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set

    fun find(request: DepartureRouteRequest, onFound: (BasePlaces) -> Unit = {}) {
        if (finding) return
        finding = true
        found = null
        failure = null
        viewModelScope.launch {
            failure = attempt {
                val answer = api.findBasePlaces(request)
                found = answer
                onFound(answer)
            }
            finding = false
        }
    }

    fun clear() {
        found = null
        failure = null
    }
}

/**
 * Chooses where to start or where to come back to: by name or address, from where the phone is, or just a region.
 *
 * @param only the one region that can be chosen, for a trip that is already made
 * @param same what the choice "the same as the start" does. Null when there is no such choice
 */
@Composable
fun BasePicker(title: String, only: String? = null, same: (() -> Unit)? = null, onClose: () -> Unit, onPick: (Base) -> Unit) {
    val app = mysteryTripApp()
    val finder = viewModel(key = "bases") { BaseFinder(app.tripApi) }
    DisposableEffect(finder) { onDispose { finder.clear() } }
    var words by remember { mutableStateOf("") }
    val usable = { place: BasePlace -> place.region != null && (only == null || place.region == only) }
    val pick = { base: Base ->
        onPick(base)
        onClose()
    }
    val here = rememberLocate { spot ->
        finder.find(DepartureRouteRequest.here(spot.lat, spot.lng)) { answer ->
            // There is only one place where the phone is, so nothing is left to choose.
            answer.places.singleOrNull()?.takeIf(usable)?.let(Base::at)?.let(pick)
        }
    }
    val busy = finder.finding || here.locating
    val search = { if (!busy && words.isNotBlank()) finder.find(DepartureRouteRequest.typed(words)) }
    val colors = SecretTheme.colors
    val english = screenLanguage() == "en"

    Dialog(onDismissRequest = onClose) {
        Surface(
            shape = RoundedCornerShape(24.dp),
            color = colors.card,
            contentColor = colors.text,
            border = BorderStroke(1.dp, colors.line),
        ) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(title, Modifier.semantics { heading() }, style = Lettering.headline)
                if (same != null) {
                    SideButton(stringResource(R.string.base_same), {
                        same()
                        onClose()
                    }, Modifier.fillMaxWidth())
                }
                OutlinedTextField(
                    words,
                    { words = it.take(DepartureRouteRequest.MAX_QUERY) },
                    Modifier.fillMaxWidth(),
                    enabled = !busy,
                    textStyle = Lettering.body,
                    label = { Text(stringResource(R.string.departure_hint), style = Lettering.note) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { search() }),
                    shape = RoundedCornerShape(14.dp),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SideButton(stringResource(R.string.base_here), here.ask, Modifier.weight(1f), enabled = !busy, icon = R.drawable.ic_here)
                    MainButton(stringResource(R.string.base_find), search, Modifier.weight(1f), enabled = !busy && words.isNotBlank(), icon = R.drawable.ic_find)
                }
                when {
                    here.locating -> Note(stringResource(R.string.departure_locating))
                    finder.finding -> Note(stringResource(R.string.base_finding))
                    here.lost -> Note(stringResource(R.string.departure_lost), warning = true)
                    finder.found?.places?.isEmpty() == true -> Note(stringResource(finder.found.reasonText()), warning = true)
                }
                FailureText(finder.failure)
                finder.found?.places.orEmpty().forEach { place ->
                    Found(
                        place,
                        region = place.region?.let { app.catalog.region(it, english) },
                        problem = when {
                            usable(place) -> null
                            only != null -> stringResource(R.string.base_only, app.catalog.region(only, english))
                            !place.nearby.isNullOrEmpty() -> stringResource(R.string.base_nearby)
                            else -> stringResource(R.string.base_not_yet)
                        },
                    ) { Base.at(place)?.let(pick) }
                    if (only == null) Nearby(place.nearby.orEmpty()) { pick(Base(it.region)) }
                }
                if (only == null && finder.found == null) {
                    Text(stringResource(R.string.base_regions), style = Lettering.cardTitle)
                    Text(stringResource(R.string.base_regions_note), style = Lettering.note, color = colors.textSoft)
                    RegionChoice { pick(Base(it)) }
                }
                PicturedText(stringResource(R.string.base_note), R.drawable.ic_lock)
                SideButton(stringResource(R.string.cancel), onClose, Modifier.fillMaxWidth())
            }
        }
    }
}

/** @param problem why it cannot be chosen, or null */
@Composable
private fun Found(place: BasePlace, region: String?, problem: String?, onClick: () -> Unit) {
    val colors = SecretTheme.colors
    Surface(
        onClick = onClick,
        enabled = problem == null,
        shape = RoundedCornerShape(14.dp),
        color = if (problem == null) colors.quiet else colors.card,
        contentColor = if (problem == null) colors.text else colors.textSoft,
        border = BorderStroke(1.dp, colors.line),
    ) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(place.name, style = Lettering.cardTitle)
                if (place.address != place.name) Text(place.address, style = Lettering.note, color = colors.textSoft)
                if (problem != null) Text(problem, style = Lettering.note, color = colors.warning)
            }
            if (region != null && problem == null) FactChip(region)
        }
    }
}

/** Where to start instead of a place no trip can start from. Only the region is taken: the times count from its station. */
@Composable
private fun Nearby(starts: List<NearbyStart>, onPick: (NearbyStart) -> Unit) {
    if (starts.isEmpty()) return
    val catalog = mysteryTripApp().catalog
    val english = screenLanguage() == "en"
    starts.forEach {
        val name = stringResource(R.string.base_nearby_start, catalog.region(it.region, english), terminal(it.terminal), it.km)
        SideButton(name, { onPick(it) }, Modifier.fillMaxWidth())
    }
    Text(stringResource(R.string.base_nearby_note), style = Lettering.note, color = SecretTheme.colors.textSoft)
}

private fun BasePlaces?.reasonText(): Int =
    if (this?.reason == "NOT_FOUND") R.string.base_not_found else R.string.base_unavailable

/** The place chosen on a button that opens [BasePicker]. */
@Composable
fun BaseField(label: String, base: Base?, @DrawableRes icon: Int, empty: String, modifier: Modifier = Modifier, onClick: () -> Unit) =
    PickField(label, base?.let { baseName(it) } ?: empty, icon, modifier, onClick)
