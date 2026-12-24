"""영어 여행의 장소 이름: '영어 · 한국어'. 숨기는 규칙은 한국어 여행과 같다."""

import json

import pytest

from app.repo.place_names import english_name, english_parts, load_names, shown_name
from app.services.cards import HANGUL, safe_title
from app.services.step_content import _leaks, build_step_content, template_missions, template_tags
from tests.test_generate import body
from tests.test_trips import client, repo  # noqa: F401

LEE = "Lee Ungno Museum · 이응노미술관"
SUNG = "Sungsimdang Bakery (Main Store) · 성심당 본점"


def start_en(client, mode):  # noqa: F811
    made = client.post("/api/v1/courses/generate", json={**body(mode), "lang": "en"})
    assert made.status_code == 200, made.text
    r = client.post("/api/v1/trips", json={"generation_id": made.json()["generation_id"], "plan_index": 0,
                                           "reveal_mode": mode})
    assert r.status_code == 200, r.text
    return made.json(), r.json()


def test_names_file_is_clean():
    names = load_names()
    assert len(names) > 200
    assert all(n.isascii() and n == n.strip() for n in names.values())  # 번역이 빠져 한글이 남은 줄이 없다
    assert len(set(names.values())) == len(names)  # 두 장소가 같은 영어 이름을 쓰지 않는다


def test_shown_name():
    name = "원골식당(인삼어죽)"
    en = english_name("금산", name)
    assert shown_name(name, en, "en") == "Wongol Restaurant (Ginseng Fish Porridge) · 원골식당"
    assert shown_name(name, en, "ko") == name
    # 표에 없으면 한국어 그대로
    assert shown_name("새 장소", english_name("금산", "새 장소"), "en") == "새 장소"


def test_full_english_trip_shows_both_names(client):  # noqa: F811
    made, data = start_en(client, "FULL")
    assert [p["name"] for p in made["cards"][0]["places"]][:2] == [LEE, SUNG]
    assert [s["name"] for s in data["trip"]["steps"]][:2] == [LEE, SUNG]
    assert client.get(f"/api/v1/trips/{data['share_code']}").json() == data["trip"]


@pytest.mark.parametrize("mode", ["PARTIAL", "RANDOM"])
def test_secret_english_trip_hides_both_names_until_arrival(client, mode):  # noqa: F811
    made, data = start_en(client, mode)
    text = json.dumps([made, data], ensure_ascii=False)
    assert not any(n in text for n in ("Ungno", "Sungsimdang", "Sangso", "이응노", "성심당"))
    base = f"/api/v1/trips/{data['share_code']}"
    step = client.post(f"{base}/steps/1/arrive").json()["step"]
    assert step["name"] == LEE
    skip = {"mission_id": step["missions"][0]["mission_id"], "action": "SKIP"}
    r = client.post(f"{base}/steps/1/mission", json=skip)
    assert "name" not in r.json()["next_step"]
    for _ in range(2):
        client.post(f"{base}/advance")
    assert [s["name"] for s in client.get(f"{base}/summary").json()["steps"]][:2] == [LEE, SUNG]


def test_english_name_does_not_leak_through_title_or_tag(repo):  # noqa: F811
    assert english_parts("Magoksa Temple & Baekbeom Meditation Trail") == {
        "magoksa temple & baekbeom meditation trail", "magoksa"}
    assert english_parts("National Science Museum") == {"national science museum"}  # 'National'은 흔한 말
    assert english_parts(None) == set()
    rest = ("대전", 0, ["성심당 본점"], "PARTIAL", "en", ["Sungsimdang Bakery"])
    assert safe_title("A Sungsimdang morning", *rest) == "Daejeon Mystery Course 1"
    assert safe_title("A quiet morning", *rest) == "A quiet morning"
    bakery = next(p for p in repo.places("대전") if p.name == "성심당 본점")
    assert _leaks("SUNGSIMDANG bread", bakery) and not _leaks("Fresh bread", bakery)


def test_korean_title_becomes_english_in_an_english_trip():
    """예시 코스와 규칙 코드가 짠 코스의 제목은 한국어라, 영어 여행에서는 영어 제목으로 바꾼다."""
    for mode in ("FULL", "PARTIAL", "RANDOM"):
        assert safe_title("무주 자연·풍경 산책", "무주", 1, [], mode, "en") == "Muju Nature & Scenery Day"
        assert safe_title("인삼의 고장 한 바퀴", "금산", 0, [], mode, "en") == "Geumsan Mystery Course 1"
        assert safe_title("금산 인삼의 고장 한 바퀴", "금산", 0, [], mode, "en") == "Geumsan Mystery Course 1"
        assert safe_title("무주 자연·풍경 산책", "무주", 1, [], mode) == "무주 자연·풍경 산책"


def test_template_tags_are_english_in_an_english_trip(repo):  # noqa: F811
    bakery = next(p for p in repo.places("대전") if p.name == "성심당 본점")
    assert template_tags(bakery, "en") == ["Food & Cafe"]


def test_ready_missions_are_english_in_an_english_trip(repo):  # noqa: F811
    """AI가 늦어 준비된 미션을 써도 영어 화면에 한국어가 나오지 않고, 서로 겹치지도 않는다."""
    places = repo.places("대전")
    missions = [m for _, ms in build_step_content(places, 2, "en") for m in ms]
    assert len(missions) == len(places) and not any(HANGUL.search(m["prompt"]) for m in missions)
    notes = [m["prompt"] for m in missions if m["type"] == "기록"]
    assert len(notes) > 1 and len(set(notes)) == len(notes)
    bakery = next(p for p in places if p.name == "성심당 본점")
    [photo] = template_missions(bakery, 2, "en")
    assert photo["type"] == "사진" and not HANGUL.search(photo["photo_question"])
    assert HANGUL.search(template_missions(bakery, 2)[0]["prompt"])
