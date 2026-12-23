"""대화로 일정 바꾸기 (12/23): 제안과 적용. 네트워크·실제 DB·실제 AI 없음."""

import json
import logging
import time as clock
import uuid
from datetime import date, datetime, timedelta

import pytest
from agent_io import ChatIntent, GenerateRequest, StepTagsMissions, ValidationResult
from fastapi.testclient import TestClient

from app import config
from app.agent import tags
from app.agent.llm import LLMError
from app.main import app
from app.repo.trips import MemoryTripRepo
from app.routes import get_trip_deps
from app.services import build_tools, trip_change
from app.services.generate import MemoryGenerationStore
from app.services.step_content import without_repeats
from app.services.trips import TripDeps
from app.transit import build_travel_service
from tests.test_generate import body, plan, registry, walk  # noqa: F401
from tests.test_start_return import wide  # noqa: F401
from tests.test_trips import NOON, client, repo, start, valid  # noqa: F401

SAID = "표식글자 비 와서 바꾸고 싶어"
RULES = config.rules()


def wish(action="SWAP", **kw):
    return ChatIntent(kind="CHANGE", action=action, **kw)


@pytest.fixture
def trip(client, monkeypatch):  # noqa: F811
    """이응노(도착) → 성심당 → 상소동. 걷기 15분씩."""
    monkeypatch.setenv("TRIP_CHAT", "on")
    monkeypatch.setattr(trip_change, "now_kst", lambda: client.at)
    client.at = NOON
    client.trips.travel = walk
    client.views = []
    client.wish = wish()

    def fake(view):
        client.views.append(view)
        if isinstance(client.wish, Exception):
            raise client.wish
        return client.wish

    client.trips.chat_fn = fake
    begin(client)
    return client


def begin(client, mode="PARTIAL", arrive=True):  # noqa: F811
    client.code = start(client, mode)["share_code"]
    client.url = f"/api/v1/trips/{client.code}"
    if arrive:
        assert client.post(f"{client.url}/steps/1/arrive").status_code == 200
    return client


def say(c, want=None, message=SAID, **extra):
    c.wish = want or c.wish
    return c.post(f"{c.url}/chat", json={"message": message, **extra})


def record(c):
    return c.trips.trips.load(c.code)


def names(c):
    return [s.name.split()[0] for s in record(c).steps]


def do(c, answer):
    return c.post(f"{c.url}/changes/{answer.json()['proposal']['change_id']}/apply")


def photo(c):
    """바뀌면 안 되는 것 전부."""
    t = record(c)
    return ([(s.seq, s.place_id, s.status, s.planned_arrive_at, s.tags) for s in t.steps], t.change_count,
            t.leave_last_place_by, t.current_check)


# ---------------------------------------------------------------- 제안
def test_swap_is_proposed_and_changes_nothing(trip, registry):  # noqa: F811
    before = photo(trip)
    r = say(trip, wish(seq=3, indoor=True, echo="비가 와서 실내가 좋으시군요."))
    assert r.status_code == 200, r.text
    valid(registry, "TripChatResponse", r.json())
    got, p = r.json(), r.json()["proposal"]
    assert got["kind"] == "PROPOSAL" and got["message"].startswith("비가 와서 실내가 좋으시군요. 3번")
    assert (p["action"], p["seq"], p["stops_before"], p["stops_after"]) == ("SWAP", 3, 3, 3)
    new = trip.trips.places.place(record(trip).pending_change["seen"][0])
    assert new.indoor and p["category"] == new.categories[0] and "name" not in p
    assert p["expires_at"] == (NOON + timedelta(minutes=RULES["chat_proposal_ttl_min"])).isoformat()
    assert photo(trip) == before


def test_meal_stays_a_meal_unless_asked(trip):
    say(trip, wish(seq=2))
    food = trip.trips.places.place(record(trip).pending_change["seen"][0])
    assert food.name.startswith("대복식당")
    say(trip, wish(seq=2, avoid_categories=["맛집·카페"]))
    other = trip.trips.places.place(record(trip).pending_change["seen"][-1])
    assert "맛집·카페" not in other.categories


def test_a_restaurant_is_not_offered_unasked(trip):
    say(trip, wish(seq=3))
    assert "맛집·카페" not in trip.trips.places.place(record(trip).pending_change["seen"][0]).categories


def test_something_else_shows_other_places_until_none_is_left(trip):
    kinds = [say(trip, wish(seq=3)).json()["kind"] for _ in range(6)]
    seen = record(trip).pending_change["seen"]
    assert kinds[0] == "PROPOSAL" and kinds[-1] == "CANNOT"
    assert len(seen) == len(set(seen)) == kinds.count("PROPOSAL") >= 2
    assert not {s.place_id for s in record(trip).steps} & set(seen)
    last = say(trip).json()
    assert "proposal" not in last and "다 보여 드렸어요" in last["message"]


def test_a_wish_nothing_fits_is_asked_about_not_dropped_silently(trip):
    r = say(trip, wish(seq=3, want_categories=["쉼·힐링"])).json()  # 대전에 하나뿐이고 이미 코스에 있다
    assert r["kind"] == "ASK" and "조건 없이" in r["message"] and record(trip).pending_change is None
    assert say(trip, wish(seq=3)).json()["kind"] == "PROPOSAL"


def test_free_means_no_meal_and_no_fee(trip):
    say(trip, wish(seq=2, free_only=True))
    got = trip.trips.places.place(record(trip).pending_change["seen"][0])
    assert got.fee_adult == 0 and "맛집·카페" not in got.categories


def test_nearer_is_really_nearer(trip):
    from app.services.trips import distance_m

    r = say(trip, wish(seq=3, nearer=True))
    prev, old = record(trip).steps[1:]
    new = trip.trips.places.place(record(trip).pending_change["seen"][0])
    assert r.json()["kind"] == "PROPOSAL"
    assert distance_m(prev.lat, prev.lng, new.lat, new.lng) < distance_m(prev.lat, prev.lng, old.lat, old.lng)


def test_drop_takes_the_last_place_that_is_no_meal(trip):
    p = say(trip, wish("DROP")).json()["proposal"]
    assert (p["action"], p["seq"], p["stops_after"]) == ("DROP", 3, 2)
    assert p["finish_after"] < p["finish_before"] and "category" not in p


def test_last_stop_on_the_way_is_skipped_not_dropped(trip):
    trip.post(f"{trip.url}/advance")
    trip.post(f"{trip.url}/advance")  # 3번으로 가는 중. 도착한 곳은 1번뿐
    assert record(trip).step(3).status == "OPEN"
    r = say(trip, wish("DROP")).json()
    assert r["kind"] == "CANNOT" and "건너뛰기" in r["message"]


def test_too_late_cannot_change(trip):
    before = photo(trip)
    trip.at = NOON.replace(hour=19, minute=30)  # 귀가 20:00
    r = say(trip, wish(seq=3)).json()
    assert r["kind"] == "CANNOT" and "돌아가는 시간" in r["message"] and photo(trip) == before


@pytest.mark.parametrize("seq", [1, 7])
def test_a_place_behind_is_not_changed(trip, seq):
    assert say(trip, wish(seq=seq)).json()["kind"] == "ASK"
    assert record(trip).pending_change is None


@pytest.mark.parametrize(("kind", "out"), [("UNCLEAR", "ASK"), ("SECRET", "CANNOT"), ("OFF_TOPIC", "CANNOT")])
def test_other_talk(trip, registry, kind, out):  # noqa: F811
    r = say(trip, ChatIntent(kind=kind)).json()
    valid(registry, "TripChatResponse", r)
    assert r["kind"] == out


# ---------------------------------------------------------------- 숨김·기록
@pytest.mark.parametrize("mode", ["FULL", "PARTIAL", "RANDOM"])
def test_hidden_places_stay_hidden(trip, registry, mode, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    begin(trip, mode)
    r = say(trip, wish(seq=3, indoor=True, echo="표식글자군요."),
            history=[{"role": "USER", "text": "지난표식"}])
    valid(registry, "TripChatResponse", r.json())
    steps = record(trip).steps[1:]
    new = trip.trips.places.place(record(trip).pending_change["seen"][0])
    view, card = trip.views[-1].model_dump_json(), r.json()["proposal"]
    assert [s.seq for s in trip.views[-1].steps] == [2, 3]
    for text in (view, r.text):
        for s in [*steps, new]:
            assert getattr(s, "place_id", getattr(s, "id", "")) not in text
        assert "중앙로역" not in text
    for s in steps:
        assert (s.name in view) == (mode == "FULL")
        assert s.name not in r.text
    assert (s.category in view) == (mode != "RANDOM")
    assert ("name" in card, "category" in card) == (mode == "FULL", mode != "RANDOM")
    assert (new.name in r.text) == (mode == "FULL")
    # 여행자의 글은 DB에 갈 값에도 로그에도 없다
    kept = json.dumps([record(trip).pending_change, record(trip).current_check], ensure_ascii=False)
    logged = " ".join(x.getMessage() for x in caplog.records if x.name.startswith("app"))
    assert "PROPOSAL" in logged
    for word in ("표식글자", "지난표식", trip.code, *(s.name for s in [*steps, new])):
        assert word not in kept and word not in logged


@pytest.mark.parametrize("echo", ["상소동은 싫으시군요.", "성심당 말고요.", "대복식당이 좋아요."])
def test_a_sentence_with_a_place_name_is_dropped(trip, echo):
    r = say(trip, wish(seq=3, echo=echo)).json()
    assert r["kind"] == "PROPOSAL" and r["message"].startswith("3번 장소를")


def test_english_trip_answers_in_english(trip):
    record(trip).lang = "en"
    assert say(trip, wish(seq=3)).json()["message"].startswith("Shall we swap stop 3")


def test_the_answer_follows_the_language_on_the_screen(trip):
    assert say(trip, wish(seq=3), lang="en").json()["message"].startswith("Shall we swap stop 3")
    assert trip.views[-1].lang == "en" and record(trip).lang == "ko"
    assert say(trip, wish(seq=3)).json()["message"].startswith("3번 장소를")
    assert say(trip, wish(seq=3), lang="fr").status_code == 422


# ---------------------------------------------------------------- 쓸 수 없을 때
def test_not_ready_before_the_first_place_and_when_off(trip, registry, monkeypatch):  # noqa: F811
    trip_data = trip.get(trip.url).json()
    valid(registry, "TripPublic", trip_data)
    assert trip_data["can_chat"] is True
    monkeypatch.setenv("TRIP_CHAT", "")
    assert trip.get(trip.url).json()["can_chat"] is False and say(trip).json()["code"] == "CHAT_NOT_READY"
    monkeypatch.setenv("TRIP_CHAT", "on")
    begin(trip, arrive=False)
    assert trip.get(trip.url).json()["can_chat"] is False
    r = say(trip)
    assert (r.status_code, r.json()["code"]) == (409, "CHAT_NOT_READY") and trip.views == []
    arrived = trip.post(f"{trip.url}/steps/1/arrive").json()
    valid(registry, "ArriveResponse", arrived)
    assert arrived["can_chat"] is True


def test_limits(trip):
    record(trip).chat_count = RULES["chat_max_per_trip"] - 1
    assert say(trip).status_code == 200
    r = say(trip)
    assert (r.status_code, r.json()["code"]) == (409, "CHAT_LIMIT") and len(trip.views) == 1
    record(trip).chat_count, record(trip).change_count = 0, RULES["chat_change_max_per_trip"]
    assert say(trip).json()["code"] == "CHAT_LIMIT"


def test_ai_failures(trip, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    def code(want):
        r = say(trip, want)
        assert r.status_code == 502, r.text
        return r.json()["code"]

    assert code(LLMError(kind="transport", message=SAID)) == "CHAT_UNAVAILABLE"
    assert code(RuntimeError(SAID)) == "CHAT_UNAVAILABLE"
    monkeypatch.setattr(trip_change.config, "rules", lambda: {**RULES, "chat_timeout_sec": 0.05})
    trip.trips.chat_fn = lambda view: clock.sleep(0.3)
    assert code(None) == "CHAT_UNAVAILABLE"
    trip.trips.chat_fn = None
    assert code(None) == "CHAT_UNAVAILABLE"
    assert "표식글자" not in caplog.text


@pytest.mark.parametrize("bad", [
    {"message": ""}, {"message": "  "}, {"message": "가" * 201}, {"message": "가", "x": 1}, {},
    {"message": "가", "history": [{"role": "USER", "text": "가"}] * 5},
    {"message": "가", "history": [{"role": "USER", "text": "가" * 201}]},
    {"message": "가", "history": [{"role": "SYSTEM", "text": "가"}]}])
def test_bad_requests(trip, bad):
    assert trip.post(f"{trip.url}/chat", json=bad).status_code == 422 and trip.views == []


# ---------------------------------------------------------------- 적용
def finish(c):
    """남은 단계를 도착 → 건너뛰기로 끝내고 요약을 본다."""
    while (t := c.get(c.url).json())["status"] != "FINISHED":
        seq = t["current_seq"]
        step = c.post(f"{c.url}/steps/{seq}/arrive").json()["step"]
        r = c.post(f"{c.url}/steps/{seq}/mission",
                   json={"mission_id": step["missions"][0]["mission_id"], "action": "SKIP"})
        assert r.status_code == 200, r.text
    return c.get(f"{c.url}/summary").json()


def test_apply_swap(trip, registry):  # noqa: F811
    first, second, old = list(record(trip).steps)
    r = say(trip, wish(seq=3, indoor=True))
    new = trip.trips.places.place(record(trip).pending_change["seen"][0])
    done = do(trip, r)
    assert done.status_code == 200, done.text
    valid(registry, "TripPublic", done.json())
    assert done.json() == trip.get(trip.url).json()
    t = record(trip)
    assert t.steps[0] is first and [s.seq for s in t.steps] == [1, 2, 3]
    assert t.steps[1].missions == second.missions and t.steps[1].place_id == second.place_id
    assert t.steps[2].place_id == new.id != old.place_id and t.steps[2].status == "LOCKED"
    assert t.steps[2].tags and t.steps[2].missions and t.steps[2].missions != old.missions
    assert t.steps[2].planned_leave_at.isoformat() == r.json()["proposal"]["finish_after"]
    assert (t.change_count, t.pending_change) == (1, None)
    assert new.name not in done.text
    assert [s["name"].split()[0] for s in finish(trip)["steps"]][-1] == new.name.split()[0]


def mission(type_, prompt):
    return {"mission_id": str(uuid.uuid4()), "type": type_, "prompt": prompt, "skippable": True}


def same_for_all(steps, party, lang, forbidden=None):
    """새 장소만 받으면 앞에서 낸 문장을 모르는 A6."""
    return [StepTagsMissions(seq=s.seq, tags=["하나", "둘"], missions=[
        mission("기록", tags.RECORD_TEMPLATES[0]["ko"]), mission("게임", tags.GAME_TEMPLATES[0]["ko"])])
        for s in steps]


@pytest.mark.parametrize(("games_before", "games_after"), [(0, 1), (1, 2), (2, 2)])
def test_swapped_place_does_not_repeat_missions(trip, games_before, games_after):
    """새 장소의 미션은 이미 간 곳·남는 곳과 겹치지 않고, 게임은 코스에 2개까지다."""
    steps = record(trip).steps
    for i, s in enumerate(steps[:2]):
        s.missions[:] = [mission("기록", tags.RECORD_TEMPLATES[i]["ko"])]
        if i < games_before:
            s.missions.append(mission("게임", tags.GAME_TEMPLATES[i]["ko"]))
    trip.trips.tags_fn = same_for_all
    assert do(trip, say(trip, wish(seq=3, indoor=True))).status_code == 200
    after = record(trip).steps
    for kind, count in (("게임", games_after), ("기록", 3)):
        texts = [m["prompt"] for s in after for m in s.missions if m["type"] == kind]
        assert len(texts) == len(set(texts)) == count


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_without_repeats_in_both_languages(repo, lang):  # noqa: F811
    place = next(p for p in repo.places() if "이응노" in p.name)
    game, note = tags.GAME_TEMPLATES[0][lang], tags.RECORD_TEMPLATES[0][lang]
    new = [(["a"], [mission("기록", note), mission("게임", game)])]
    kept = [mission("기록", note), mission("게임", game)]
    [(_, got)] = without_repeats(new, [place], kept, lang)
    assert got[0]["prompt"] in {t[lang] for t in tags.RECORD_TEMPLATES} - {note}
    assert got[1]["prompt"] in {t[lang] for t in tags.GAME_TEMPLATES} - {game}
    # 게임이 이미 두 개면 뺀다. 게임뿐이던 장소에도 미션은 하나 남는다
    full = [mission("게임", t[lang]) for t in tags.GAME_TEMPLATES[1:3]]
    [(_, got)] = without_repeats([(["a"], [mission("게임", game)])], [place], full, lang)
    assert [m["type"] for m in got] == ["기록"]


@pytest.mark.parametrize("seq", [2, 3])
def test_apply_drop_and_finish(trip, seq):
    kept = [n for i, n in enumerate(names(trip), 1) if i != seq]
    assert do(trip, say(trip, wish("DROP", seq=seq))).status_code == 200
    assert names(trip) == kept and [s.seq for s in record(trip).steps] == [1, 2]
    assert len(finish(trip)["steps"]) == 2


def test_dropping_everything_left_ends_after_this_place(trip):
    for _ in range(2):
        assert do(trip, say(trip, wish("DROP"))).status_code == 200
    assert names(trip) == ["이응노미술관"] and trip.get(trip.url).json()["can_chat"] is False
    assert finish(trip)["status"] == "FINISHED"


def test_swap_the_open_step_keeps_it_open(trip):
    trip.post(f"{trip.url}/advance")
    assert record(trip).step(2).status == "OPEN"
    done = do(trip, say(trip, wish())).json()
    assert [s["status"] for s in done["steps"]] == ["SKIPPED", "OPEN", "LOCKED"] and done["current_seq"] == 2
    assert names(trip)[1] == "대복식당" and done["steps"][0]["arrived_at"]


def test_proposal_is_gone(trip):
    old = say(trip, wish(seq=3))
    new = say(trip, wish(seq=3))
    before = photo(trip)

    def gone(answer):
        r = do(trip, answer)
        return (r.status_code, r.json().get("code")) == (409, "CHANGE_GONE") and photo(trip) == before

    assert gone(old)  # 새 제안이 오면 앞의 것은 못 쓴다
    trip.at = NOON + timedelta(minutes=RULES["chat_proposal_ttl_min"], seconds=1)
    assert gone(new)
    trip.at = NOON
    assert do(trip, new).status_code == 200
    before = photo(trip)
    assert gone(new)  # 두 번 눌러도 한 번만
    late = say(trip, wish(seq=3))
    trip.post(f"{trip.url}/advance")
    trip.post(f"{trip.url}/steps/2/arrive")
    before = photo(trip)
    assert gone(late)  # 그사이 도착했다


def test_apply_checks_the_clock_again(trip, monkeypatch):
    r = say(trip, wish(seq=3))
    before = photo(trip)
    monkeypatch.setattr(trip_change.config, "rules", lambda: {**RULES, "chat_proposal_ttl_min": 999})
    trip.at = NOON.replace(hour=19, minute=30)
    assert do(trip, r).json()["code"] == "CHANGE_GONE" and photo(trip) == before


def test_arriving_at_the_same_moment_wins(trip):
    """검증하는 사이 도착하면 저장소가 막는다."""
    r = say(trip, wish(seq=3))
    t = record(trip)
    ahead = t.steps[1:]
    t.steps[1].status = "ARRIVED"
    ok = trip.trips.trips.replace_rest(
        t, change_id=r.json()["proposal"]["change_id"], ahead=ahead, steps=[], current_check={},
        leave_last_place_by=NOON, return_alert_at=NOON)
    assert ok is False and len(record(trip).steps) == 3 and record(trip).change_count == 0


# ---------------------------------------------------------------- 차를 타고 간 여행
@pytest.fixture
def buyeo(wide, monkeypatch):  # noqa: F811
    """대전 → 부여 (실제 이동 시간 추정). 국립부여박물관 → 구드래돌쌈밥 → 궁남지."""
    monkeypatch.setenv("TRIP_CHAT", "on")
    monkeypatch.setattr("app.services.trips.now_kst", lambda: c.at)
    monkeypatch.setattr(trip_change, "now_kst", lambda: c.at)
    asked = GenerateRequest.model_validate(body("PARTIAL", start="08:00", end="21:00"))
    course = plan(wide, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지")
    check = build_tools(wide, asked, region="부여",
                        travel=build_travel_service(wide, use_env=False)).validate_plan(course)
    assert check.passed
    store = MemoryGenerationStore()
    made_by = str(uuid.uuid4())
    store.rows[made_by] = {"id": made_by, "request": asked.model_dump(mode="json"), "region": "부여",
                           "plans": [course.model_dump(mode="json")],
                           "checks": [check.model_dump(mode="json")], "error_code": None}
    deps = TripDeps(trips=MemoryTripRepo(store), places=wide)
    app.dependency_overrides[get_trip_deps] = lambda: deps
    c = TestClient(app)
    c.trips, c.at, c.wish = deps, NOON, wish()
    deps.chat_fn = lambda view: c.wish
    made = c.post("/api/v1/trips", json={"generation_id": made_by, "plan_index": 0, "reveal_mode": "PARTIAL"})
    c.code = made.json()["share_code"]
    c.url = f"/api/v1/trips/{c.code}"
    c.at = record(c).steps[0].planned_arrive_at
    c.post(f"{c.url}/steps/1/arrive")
    yield c
    app.dependency_overrides.clear()


def test_the_rest_is_timed_like_the_first_plan(buyeo):
    t = record(buyeo)
    rest = trip_change.rest_of(buyeo.trips, t, buyeo.at)
    stays = [(x.start_at, x.end_at) for x in rest.before.timeline if x.kind == "STAY"]
    assert stays == [(s.planned_arrive_at, s.planned_leave_at) for s in t.steps[1:]]
    assert rest.before.passed and rest.gap == timedelta(0)
    first = ValidationResult.model_validate(buyeo.trips.trips.generation(t.generation_id)["checks"][0])
    # 남은 예산 = 처음 예산 − 이미 쓴 교통비(부여까지 온 차 등)
    assert rest.budget == 30000 - (first.cost.transit - rest.before.cost.transit) < 30000


def test_the_way_to_a_chosen_end_is_not_forgotten(buyeo):
    """고른 도착 위치는 저장하지 않는다. 처음 계산과의 차이만큼 새 일정도 일찍 떠나게 한다."""
    t = record(buyeo)
    t.leave_last_place_by -= timedelta(minutes=40)
    t.return_alert_at -= timedelta(minutes=40)
    assert trip_change.rest_of(buyeo.trips, t, buyeo.at).gap == timedelta(minutes=40)
    alert = t.leave_last_place_by - t.return_alert_at
    assert do(buyeo, say(buyeo, wish("DROP", seq=2))).status_code == 200  # 마지막 장소는 그대로
    after = record(buyeo)
    assert after.leave_last_place_by - after.return_alert_at == alert
    # 다시 바꿔도 40분이 두 번 빠지지 않는다
    assert trip_change.rest_of(buyeo.trips, after, buyeo.at).gap == timedelta(minutes=40)


def test_rides_after_a_change(buyeo, registry):  # noqa: F811
    was = buyeo.get(buyeo.url).json()
    now = do(buyeo, say(buyeo, wish("DROP", seq=3))).json()
    valid(registry, "TripPublic", now)
    assert now["outbound_bus"] == was["outbound_bus"] is not None
    assert now["outbound_rides"] == was["outbound_rides"]
    assert now["return_rides"]
    assert now["return_bus"]["planned_depart_at"] <= was["return_bus"]["planned_depart_at"]
    assert now["planned_leave_at"] <= was["planned_leave_at"]
    assert now["return_alert_at"] < now["leave_last_place_by"]


def home_at(c):
    return c.get(c.url).json()["return_rides"][0]["depart_at"][11:16]


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_another_ride_home_is_told_before_the_change(buyeo, lang):
    """돌아오는 차가 달라지면 제안에서 몇 시 차로 바뀌는지 말한다 (표를 미리 샀을 수 있다)."""
    was = home_at(buyeo)
    r = say(buyeo, wish("DROP", seq=3), lang=lang)
    assert do(buyeo, r).status_code == 200
    now, said = home_at(buyeo), r.json()["message"]
    assert now != was and was in said and now in said and said.index(was) < said.index(now)
    assert "샀다면" not in said and "tickets" not in said  # 이 버스는 창구에서만 산다


def test_ride_note_only_when_the_ride_changes():
    def ride(at, terminal="부여시외버스터미널", **more):
        return {"depart_at": f"2026-12-24T{at}:00+09:00", "mode": "시외버스",
                "from_terminal": terminal, **more}

    note = trip_change._ride_note
    assert note([ride("17:48")], [ride("17:48")], "ko") == "" == note([], [ride("17:48")], "ko")
    assert note([ride("17:48")], [ride("18:20")], "ko") == "돌아오는 차는 17:48 대신 18:20 차로 바뀌어요."
    train = [ride("17:48", booking_sites=[{}])]
    assert note(train, [ride("18:20")], "ko").endswith("표를 이미 샀다면 먼저 확인해 주세요.")
    assert "bought tickets" in note(train, [ride("18:20")], "en")
    # 갈아타는 차만 달라져도, 시각은 같고 타는 곳만 달라져도 말한다
    two = [ride("17:48"), ride("19:10")]
    assert "19:10 대신 19:40" in note(two, [ride("17:48"), ride("19:40")], "ko")
    assert note([ride("17:48")], [ride("17:48", "다른 정류장")], "ko") == "돌아오는 차도 다른 차로 바뀌어요."
    assert note(two, [ride("17:48")], "ko") == "돌아오는 차도 다른 차로 바뀌어요."


def test_a_ride_other_than_told_is_not_applied(buyeo):
    r = say(buyeo, wish("DROP", seq=3))
    record(buyeo).pending_change["rides"][0][0] = "2026-12-24T23:00:00+09:00"
    before = photo(buyeo)
    assert do(buyeo, r).json()["code"] == "CHANGE_GONE" and photo(buyeo) == before


def test_no_ride_note_without_a_ride(trip):
    assert "돌아오는 차" not in say(trip, wish(seq=3)).json()["message"]


def test_all_dropped_still_shows_the_way_home(buyeo, registry):  # noqa: F811
    for _ in range(2):
        last = do(buyeo, say(buyeo, wish("DROP")))
        assert last.status_code == 200, last.text
    valid(registry, "TripPublic", last.json())
    assert len(last.json()["steps"]) == 1 and last.json()["return_bus"]


def test_changes_add_up_in_the_budget(buyeo):
    before = trip_change.rest_of(buyeo.trips, record(buyeo), buyeo.at)
    do(buyeo, say(buyeo, wish("DROP", seq=3)))
    after = trip_change.rest_of(buyeo.trips, record(buyeo), buyeo.at)
    assert after.budget == before.budget  # 아직 아무 데도 안 갔으니 남은 예산은 그대로


def test_another_day_uses_the_planned_time(buyeo):
    """여행 날이 아닌 날 시험해도 계획한 시각으로 검증한다."""
    planned = record(buyeo).steps[0].planned_leave_at
    other = datetime.combine(date(2026, 12, 20), planned.timetz())
    assert trip_change.rest_of(buyeo.trips, record(buyeo), other).depart == planned
