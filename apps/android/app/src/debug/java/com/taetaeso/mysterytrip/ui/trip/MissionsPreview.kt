package com.taetaeso.mysterytrip.ui.trip

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.tooling.preview.Preview
import androidx.lifecycle.viewmodel.compose.viewModel
import com.taetaeso.mysterytrip.alert.ReturnAlert
import com.taetaeso.mysterytrip.data.FakeTripApi
import com.taetaeso.mysterytrip.data.TripDiary
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.MissionType
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.TripCreateRequest
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.ui.theme.Day
import com.taetaeso.mysterytrip.ui.theme.SecretTheme

/** A place with one mission of every kind. The examples of the contract have photo missions only. */
@Preview
@Composable
fun EveryMission() {
    val assets = LocalContext.current.applicationContext.assets
    val api = FakeTripApi { name ->
        val text = assets.open("contracts/examples/$name.json").bufferedReader().use { it.readText() }
        if (name == "arrive_response") withEveryMission(text) else text
    }
    val model = viewModel { TripViewModel(api, TripDiary(), NoAlert, arrivalRadius = 100, code = "K7QF2M9X") }
    LaunchedEffect(Unit) {
        api.createTrip(TripCreateRequest("any", 0, RevealMode.PARTIAL))
        model.load()
    }
    LaunchedEffect(model.trip == null) { if (model.trip != null) model.arrive() }

    val trip = model.trip ?: return
    val place = model.place ?: return
    SecretTheme(Day, darkTop = true) { PlacePage(model, trip, place, onWayHome = {}) }
}

private object NoAlert : ReturnAlert {
    override fun watch(trip: TripPublic) = Unit
    override fun forget() = Unit
}

private fun withEveryMission(example: String): String {
    val answer = ContractJson.decodeFromString<ArriveResponse>(example)
    val mission = answer.step.missions.first()
    val missions = MissionType.entries.map { mission.copy(missionId = it.name, type = it) }
    return ContractJson.encodeToString(ArriveResponse.serializer(), answer.copy(step = answer.step.copy(missions = missions)))
}
