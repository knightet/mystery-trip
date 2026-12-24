"""B9-1 사진 미션 제출: 가짜 판정으로 통과·실패·시간 초과·판정 없음, 크기·형식, 사진을 남기지 않는지.

흐름은 test_trips와 같은 코스(이응노 → 성심당(사진 미션) → 상소동). 네트워크·DB 없음.
"""

import json
import logging
import tempfile
import time
from dataclasses import replace

import pytest

from app.repo import MissionRow
from app.services import photo as photo_mod
from app.services.step_content import template_missions
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2048
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 2048


class FakeJudge:
    def __init__(self, answer=True, sleep=0.0, error=None):
        self.answer, self.sleep, self.error, self.calls = answer, sleep, error, []

    def __call__(self, data, content_type, question, lang):
        self.calls.append((len(data), content_type, question, lang))
        if self.sleep:
            time.sleep(self.sleep)
        if self.error:
            raise self.error
        return self.answer


def at_photo_step(client):  # noqa: F811
    """1단계를 건너뛰고 2단계(성심당, 사진 미션)에 도착한 상태."""
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    m1 = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    client.post(f"{base}/steps/1/mission", json={"mission_id": m1, "action": "SKIP"})
    step = client.post(f"{base}/steps/2/arrive").json()["step"]
    assert step["missions"][0]["type"] == "사진"
    return code, base, step["missions"][0]["mission_id"]


def send(client, base, mid, data=PNG, name="p.png", ctype="image/png", action="DONE"):  # noqa: F811
    files = {"photo": (name, data, ctype)} if data is not None else None
    return client.post(f"{base}/steps/2/mission", data={"mission_id": mid, "action": action}, files=files)


@pytest.mark.parametrize("answer,result", [(True, "PASSED"), ({"passed": False}, "FAILED")])
def test_photo_pass_and_fail(client, registry, answer, result):  # noqa: F811
    judge = client.trips.photo_judge = FakeJudge(answer)
    passed = result == "PASSED"
    code, base, mid = at_photo_step(client)
    r = send(client, base, mid, data=JPG, name="a.jpg", ctype="image/jpeg")
    assert r.status_code == 200, r.text
    valid(registry, "MissionResponse", r.json())
    m = r.json()
    # 처음 틀리면 단계가 닫히지 않는다 (한 번 더 보낼 수 있다)
    assert (m["result"], m["stamp"], m["step"]["status"]) == (result, passed, "DONE" if passed else "ARRIVED")
    assert m["next_step"]["status"] == "OPEN" if passed else m["next_step"] is None
    # 판정 함수에는 사진·형식(파일 내용으로 판단)·판정 질문만 간다
    assert judge.calls == [(len(JPG), "image/jpeg", "대표 빵 인증샷", "ko")]
    # 저장된 여행에 사진이 없다 (결과만)
    saved = client.trips.trips.load(code).step(2)
    assert saved.mission_result == result and "\\u00ff" not in json.dumps(saved.missions)


@pytest.mark.parametrize("second,result", [(True, "PASSED"), (False, "FAILED")])
def test_wrong_photo_gets_one_more_try(client, registry, second, result):  # noqa: F811
    """처음 틀리면 한 번 더. 두 번째는 맞든 틀리든 단계가 끝나고 다음이 열린다."""
    client.trips.photo_judge = FakeJudge(False)
    code, base, mid = at_photo_step(client)
    assert send(client, base, mid).json()["result"] == "FAILED"
    trip = client.get(base).json()  # 앱을 껐다 켠 것과 같다
    valid(registry, "TripPublic", trip)
    assert (trip["current_seq"], trip["steps"][1]["status"], trip["steps"][1]["mission_result"]) \
        == (2, "ARRIVED", "FAILED")
    assert client.trips.trips.load(code).step(2).completed_at is None

    client.trips.photo_judge = FakeJudge(second)
    m = send(client, base, mid).json()
    assert (m["result"], m["stamp"], m["step"]["status"]) == (result, second, "DONE")
    assert m["next_step"]["seq"] == 3
    assert send(client, base, mid).json()["code"] == "STEP_ALREADY_DONE"


def test_wrong_photo_then_skip(client):  # noqa: F811
    client.trips.photo_judge = FakeJudge(False)
    _, base, mid = at_photo_step(client)
    send(client, base, mid)
    m = send(client, base, mid, data=None, action="SKIP").json()
    assert (m["result"], m["step"]["status"], m["next_step"]["seq"]) == ("SKIPPED", "SKIPPED", 3)


def test_photo_judge_timeout_then_skip(client, monkeypatch):  # noqa: F811
    rules = {**photo_mod.config.rules(), "photo_judge_timeout_sec": 0.05}
    monkeypatch.setattr(photo_mod.config, "rules", lambda: rules)
    client.trips.photo_judge = FakeJudge(sleep=0.5)
    code, base, mid = at_photo_step(client)
    r = send(client, base, mid)
    assert (r.status_code, r.json()["code"]) == (502, "PHOTO_JUDGE_FAILED")
    assert "건너뛰" in r.json()["message_ko"] and "다시 찍어" not in r.json()["message_ko"]
    assert client.trips.trips.load(code).step(2).status == "ARRIVED"  # 그대로라 건너뛸 수 있다
    r = send(client, base, mid, data=None, action="SKIP")  # multipart로 건너뛰기
    assert r.status_code == 200 and r.json()["result"] == "SKIPPED"


def test_photo_judge_error_and_unavailable(client, caplog):  # noqa: F811
    client.trips.photo_judge = FakeJudge(error=RuntimeError("model said: secret-photo-detail"))
    _, base, mid = at_photo_step(client)
    with caplog.at_level(logging.INFO):
        r = send(client, base, mid)
    assert (r.status_code, r.json()["code"]) == (502, "PHOTO_JUDGE_FAILED")
    assert "secret-photo-detail" not in caplog.text and "PNG" not in caplog.text

    client.trips.photo_judge = None  # A6-1이 아직 없을 때
    r = send(client, base, mid)
    assert (r.status_code, r.json()["code"]) == (502, "PHOTO_JUDGE_UNAVAILABLE")
    assert "준비" in r.json()["message_ko"] and "건너뛰" in r.json()["message_ko"]


def test_unclear_photo_asks_to_take_it_again(client, registry):  # noqa: F811
    """AI가 애매하다고 하면 다시 찍으라고 하고, 다시 보낸 사진으로 도장을 받을 수 있다."""
    from app.agent.llm import LLMError

    client.trips.photo_judge = FakeJudge(LLMError("unclear", "사진만으로 판정하기 애매하다"))
    code, base, mid = at_photo_step(client)
    r = send(client, base, mid)
    assert (r.status_code, r.json()["code"]) == (502, "PHOTO_JUDGE_FAILED")
    assert "다시 찍어" in r.json()["message_ko"]
    valid(registry, "Error", r.json())
    client.trips.photo_judge = FakeJudge(True)
    assert send(client, base, mid).json()["result"] == "PASSED"


def test_photo_size_and_type_checks(client, registry):  # noqa: F811
    judge = client.trips.photo_judge = FakeJudge()
    _, base, mid = at_photo_step(client)
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * photo_mod.PHOTO_MAX_BYTES
    r = send(client, base, mid, data=big)
    assert (r.status_code, r.json()["code"]) == (413, "PHOTO_TOO_LARGE")
    valid(registry, "Error", r.json())
    r = send(client, base, mid, data=b"GIF89a" + b"\x00" * 100, name="x.png", ctype="image/png")
    assert (r.status_code, r.json()["code"]) == (422, "PHOTO_UNSUPPORTED_TYPE")  # 이름·형식보다 내용
    r = send(client, base, mid, data=None)
    assert (r.status_code, r.json()["code"]) == (422, "PHOTO_REQUIRED")
    r = client.post(f"{base}/steps/2/mission", data={"action": "DONE"}, files={"photo": ("p.png", PNG)})
    assert (r.status_code, r.json()["code"]) == (422, "VALIDATION_ERROR")  # mission_id 빠짐
    assert judge.calls == []


def test_photo_on_non_photo_mission_is_rejected(client):  # noqa: F811
    client.trips.photo_judge = FakeJudge()
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    mid = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]  # 퀴즈
    r = client.post(f"{base}/steps/1/mission", data={"mission_id": mid, "action": "ANSWER", "answer": "고암"},
                    files={"photo": ("p.png", PNG, "image/png")})
    assert (r.status_code, r.json()["code"]) == (422, "VALIDATION_ERROR")


def test_photo_stays_in_memory(client, monkeypatch):  # noqa: F811
    """1MB가 넘는 사진도 임시 파일로 옮기지 않는다 (Starlette 기본은 1MB 넘으면 디스크)."""
    def no_disk(self):
        raise AssertionError("사진이 임시 파일로 옮겨짐")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", no_disk)
    judge = client.trips.photo_judge = FakeJudge()
    _, base, mid = at_photo_step(client)
    r = send(client, base, mid, data=b"\x89PNG\r\n\x1a\n" + b"\x01" * (3 * 1024 * 1024))
    assert r.status_code == 200, r.text
    assert judge.calls[0][0] > 3 * 1024 * 1024


def test_template_photo_question():
    from app.repo import FakePlaceRepo
    from tests.test_generate import FIX

    place = FakePlaceRepo.from_json(FIX).places(verified_only=False)[0]
    with_q = replace(place, missions=(MissionRow("사진", "간판 앞 인증샷", None, False,
                                                 photo_check_question="이 사진에 성심당 간판이 나오는가"),))
    assert template_missions(with_q, 2)[0]["photo_question"] == "이 사진에 성심당 간판이 나오는가"
    no_q = replace(place, missions=(MissionRow("사진", "간판 앞 인증샷", None, False),))
    assert template_missions(no_q, 2)[0]["photo_question"] == "간판 앞 인증샷"
