# ruff: noqa: E501
"""eval/dev_run.py의 집계·표 만들기 테스트. 가짜 LLM·가짜 도구, 네트워크·DB 없음."""

import importlib.util
import json
from datetime import datetime, timedelta

import pytest
from agent_io import PlanDraft, PlanStop, TimelineItem, ValidationCost, ValidationFailure, ValidationResult

from app.agent.llm import FakeLLMClient
from app.agent.pipeline import run_generation
from app.agent.prompt import PROMPT_SETS, prompt_set, render_prompts
from app.agent.replan import replan_plan
from app.config import load, rules
from app.paths import PROMPTS_DIR, REPO_ROOT
from tests.agent.conftest import answer, disjoint_plans, replan_answer
from tests.agent.fake_tools import FakeTools

pytestmark = pytest.mark.usefixtures("no_quick_fix")

REGION = "공주"
COUNT = 4


@pytest.fixture(scope="module")
def dev_run():
    spec = importlib.util.spec_from_file_location("dev_run", REPO_ROOT / "eval" / "dev_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check(stays: dict[str, datetime]) -> ValidationResult:
    """장소별 도착 시각만 정해 둔 통과 결과."""
    any_time = next(iter(stays.values()), datetime.fromisoformat("2027-01-09T09:00:00+09:00"))
    items = [
        TimelineItem(kind="STAY", place_id=p, start_at=t, end_at=t + timedelta(minutes=30), is_estimate=False)
        for p, t in stays.items()
    ]
    return ValidationResult(
        passed=True, failures=[], timeline=items,
        cost=ValidationCost(transit=0, admission=0, food_estimate=0, total=0, is_estimate=True),
        leave_last_place_by=any_time, return_alert_at=any_time,
    )


def _plan(*ids: str, stay: int = 60) -> PlanDraft:
    return PlanDraft(region=REGION, title="t", stops=[PlanStop(place_id=i, stay_min=stay) for i in ids])


# ---------------------------------------------------------------- 조건·요청


def test_cases_file_has_ten_cases_and_builds_requests(dev_run):
    cases = dev_run.load_cases()
    assert [c["id"] for c in cases] == [f"dev{i:02d}" for i in range(1, 11)]
    assert {c["expect"] for c in cases} == {"pass", "fail", "any"}
    req = dev_run.case_request(cases[1])  # dev02: 월요일
    assert req.trip_date.weekday() == 0 and req.depart_after.utcoffset() == timedelta(hours=9)
    assert req.intensity == "NORMAL" and req.seed == 2


# ---------------------------------------------------------------- 집계


def test_failure_counts_include_first_attempt_failures_by_rule(dev_run):
    fail = lambda rule: {"rule": rule, "place_id": None, "message_ko": "x", "fix_hint": "REORDER"}  # noqa: E731
    trace = [
        {
            "kind": "compose", "passed": False, "note": None,
            "failures": [fail("HOURS"), fail("HOURS"), fail("BUDGET")],
        },
        {"kind": "compose", "passed": False, "failures": [fail("HOURS")], "note": None},
        {"kind": "replan", "passed": True, "failures": [], "note": None},
        {"kind": "replan", "passed": False, "failures": [], "note": "통과했지만 겹친다"},
    ]
    # 같은 안의 같은 rule은 한 번. 규칙 없는 실패(겹침)는 NOTE
    assert dev_run.failure_counts(trace) == {"HOURS": 2, "BUDGET": 1, "NOTE": 1}


def test_stay_range_comes_from_intensity_json(dev_run):
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == "NORMAL")
    low, high = row["stay_min_low"], row["stay_min_high"]
    plans = [_plan("a", "b", stay=low), _plan("c", "d", stay=high + 1), _plan("e", stay=low - 1)]
    assert dev_run.stay_out_of_range(plans, "NORMAL") == 3


def test_short_places_have_to_keep_their_own_stay(dev_run):
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == "NORMAL")
    low, high = row["stay_min_low"], row["stay_min_high"]
    own = {"bridge": low - 20, "museum": high + 60}
    right = [_plan("bridge", stay=low - 20), _plan("museum", stay=high)]
    wrong = [_plan("bridge", stay=low), _plan("bridge", stay=low - 30), _plan("museum", stay=high + 60)]
    assert dev_run.stay_out_of_range(right, "NORMAL", own) == 0
    assert dev_run.stay_out_of_range(wrong, "NORMAL", own) == 3


def test_food_heavy_plans_counts_two_or_more(dev_run, region_candidates):
    from app.agent.planner import food_category

    food = food_category()
    foods = [c for c in region_candidates if food in c.categories]
    plain = [c for c in region_candidates if food not in c.categories]
    assert len(foods) >= 2 and len(plain) >= 2
    cands = {c.place_id: c for c in region_candidates}
    plans = [
        _plan(foods[0].place_id, foods[1].place_id, plain[0].place_id),
        _plan(foods[0].place_id, plain[1].place_id),
    ]
    assert dev_run.food_heavy_plans(plans, cands) == 1


def test_same_last_group_and_overlap(dev_run):
    same = [_plan("a", "z"), _plan("b", "z"), _plan("c", "z")]
    mixed = [_plan("a", "x"), _plan("b", "y"), _plan("c", "y")]
    assert dev_run.same_last_group(same) == 3
    assert dev_run.same_last_group(mixed) == 2
    assert dev_run.same_last_group([_plan("a")]) is None
    st = dev_run.overlap_stats([_plan("a", "b"), _plan("a", "c")])
    assert st == {"places_total": 4, "places_unique": 3, "max_pair_ratio": 0.5}


def test_night_places_arriving_before_sunset_use_timeline_only(dev_run, sample):
    night = next(c for c in sample.candidates if "야경" in c.name)
    other = next(c for c in sample.candidates if "야경" not in c.name)
    cands = {c.place_id: c for c in sample.candidates}
    sunset = "17:30"
    day = "2027-01-09"
    early = datetime.fromisoformat(f"{day}T16:00:00+09:00")
    late = datetime.fromisoformat(f"{day}T18:30:00+09:00")
    plans = [_plan(other.place_id, night.place_id), _plan(other.place_id, night.place_id)]
    checks = [
        _check({other.place_id: early, night.place_id: early}),
        _check({other.place_id: early, night.place_id: late}),
    ]
    assert dev_run.night_before_sunset(plans, checks, cands, sunset) == (1, 2)


def test_expect_match(dev_run):
    assert dev_run.expect_match("pass", True) is True and dev_run.expect_match("pass", False) is False
    assert dev_run.expect_match("fail", False) is True and dev_run.expect_match("fail", True) is False
    assert dev_run.expect_match("any", True) is None


# ---------------------------------------------------------------- 행·표 (가짜 LLM으로 실제 흐름)


def _row(dev_run, request, region_candidates, *, fail_first=False, version=None):
    cases = {c["id"]: c for c in dev_run.load_cases()}
    case = dict(cases["dev01"], region=REGION)
    first = disjoint_plans(region_candidates, REGION, COUNT)
    responses = [answer(first)]
    kw = {}
    if fail_first:
        kw["fail_places"] = {region_candidates[0].place_id: ("HOURS", "REORDER")}
        redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
        responses.append(replan_answer(redo, ["순서 변경"]))
    tools = FakeTools(request=request, candidates=region_candidates, **kw)
    run = run_generation(request, tools, client=FakeLLMClient(responses=responses), prompt_version=version)
    cands = {c.place_id: c for c in region_candidates}
    return dev_run.make_row(case, request, run, cands, 1.2), run


def test_make_row_for_clean_pass(dev_run, request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    row, _ = _row(dev_run, request_normal, region_candidates)
    assert row["ok"] and row["passed_plans"] == 3 and row["rounds"] == 1 and row["replans"] == 0
    assert row["fail_counts"] == {} and row["messages"] is None and row["within_60s"]
    assert row["prompt_version"] == prompt_set().version  # 기본 버전(서버 기본값)
    assert row["replan_prompt_version"] == prompt_set().replan_version
    assert row["expect_match"] is True  # dev01은 pass
    assert json.dumps(row, ensure_ascii=False)  # json으로 저장할 수 있다


def test_make_row_counts_passed_plans_from_the_recheck(dev_run, request_normal, region_candidates, monkeypatch):
    """원래 시각의 새 도구로 다시 검증한 수가 있으면 통과 수·ok는 그 값이다 (파이프라인 말만 믿지 않는다)."""
    monkeypatch.setenv("LLM_MODEL", "fake")
    cases = {c["id"]: c for c in dev_run.load_cases()}
    _, run = _row(dev_run, request_normal, region_candidates)
    cands = {c.place_id: c for c in region_candidates}
    case = dict(cases["dev01"], region=REGION)
    same = dev_run.make_row(case, request_normal, run, cands, 1.0, rechecked=3)
    assert same["ok"] and same["passed_plans"] == 3 and same["recheck_mismatch"] is False
    less = dev_run.make_row(case, request_normal, run, cands, 1.0, rechecked=2)
    assert not less["ok"] and less["passed_plans"] == 2 and less["recheck_mismatch"] is True
    assert less["expect_match"] is False and less["messages"] is not None


def test_for_ai_is_the_servers_function(dev_run):
    from app.services import generate

    assert dev_run._for_ai is generate._for_ai


def test_make_row_counts_replan_and_first_failure(dev_run, request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    row, run = _row(dev_run, request_normal, region_candidates, fail_first=True)
    assert row["ok"] and row["replans"] == 1 and row["rounds"] == 2
    assert row["fail_counts"] == {"HOURS": 1}  # 마지막엔 통과해도 처음 실패를 센다
    assert run.result.failures == [] or row["final_fail_rules"] == []


def test_failed_run_has_app_messages_ko_en(dev_run, request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    cases = {c["id"]: c for c in dev_run.load_cases()}
    tools = FakeTools(request=request_normal, candidates=region_candidates, always_fail=True)
    bad = disjoint_plans(region_candidates, REGION, COUNT)
    client = FakeLLMClient(responder=lambda _s, _u: answer(bad))
    run = run_generation(request_normal, tools, client=client)
    cands = {c.place_id: c for c in region_candidates}
    row = dev_run.make_row(dict(cases["dev06"], region=REGION), request_normal, run, cands, 3.0)
    assert not row["ok"] and row["reason"] is not None
    m = row["messages"]
    assert m["no_course"]["ko"] and m["no_course"]["en"]
    assert m["fallback"]["ko"] and m["fallback"]["en"]  # strings.xml의 courses_fallback (ko·en)
    assert "예시 코스" in m["fallback"]["ko"]
    text = dev_run.render_messages([row])
    assert "courses_fallback" in text and "NO_COURSE" in text


def test_tables_and_compare(dev_run, request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    a, _ = _row(dev_run, request_normal, region_candidates)
    b, _ = _row(dev_run, request_normal, region_candidates, fail_first=True)
    table = dev_run.render_table([a, b], "t")
    assert "| dev01 |" in table and "HOURS×1" in table and "3/3" in table
    assert "합계: 3개 통과 2/2건" in table
    s = dev_run.summary([a, b])
    assert s["replans"] == 1 and s["fail_counts"] == {"HOURS": 1} and s["expect_match"] == "2/2"
    cmp = dev_run.render_compare([a], [b], "v2", "v3")
    assert "v2 통과" in cmp and "v3 통과" in cmp and "| dev01 |" in cmp


def test_slow_case_is_flagged(dev_run, request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    row, run = _row(dev_run, request_normal, region_candidates)
    cases = {c["id"]: c for c in dev_run.load_cases()}
    slow = dev_run.make_row(
        dict(cases["dev01"], region=REGION), request_normal, run, {c.place_id: c for c in region_candidates},
        float(rules()["generate_timeout_sec"]) + 1,
    )
    assert not slow["within_60s"] and "60초 넘음" in dev_run.render_table([slow], "t")


def test_check_llm_refuses_fake_and_empty_key(dev_run, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    assert "fake" in dev_run.check_llm()
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "")
    assert "LLM_API_KEY" in dev_run.check_llm()  # 키 값은 말하지 않고 이름만


# ---------------------------------------------------------------- 프롬프트 버전 고르기


def test_default_version_is_defined_in_one_place():
    import app.agent.prompt as prompt_mod

    assert prompt_set().version == prompt_mod.DEFAULT_PROMPT_VERSION == prompt_mod.PROMPT_VERSION
    with pytest.raises(ValueError):
        prompt_set("v9")


def test_every_prompt_set_has_existing_files():
    for ps in PROMPT_SETS.values():
        assert (PROMPTS_DIR / ps.planner_file).exists(), ps.planner_file
        assert (PROMPTS_DIR / ps.replan_file).exists(), ps.replan_file


def test_pipeline_logs_the_version_actually_used(request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    for version in PROMPT_SETS:
        tools = FakeTools(request=request_normal, candidates=region_candidates)
        client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT))])
        run = run_generation(request_normal, tools, client=client, prompt_version=version)
        assert run.log.prompt_version == version
        assert run.log.replan_prompt_version == PROMPT_SETS[version].replan_version
        assert run.result.ok


def test_candidate_fields_per_version(request_normal, region_candidates):
    v2 = render_prompts(request_normal, region_candidates, REGION, prompt_version="v2")
    v3 = render_prompts(request_normal, region_candidates, REGION, prompt_version="v3")
    assert '"lat"' not in v2.user and '"lng"' not in v2.user  # v2 입력은 그대로
    assert '"lat"' in v3.user and '"lng"' in v3.user
    assert v3.unresolved == []


def test_v4_tells_both_prompts_to_keep_short_stays(request_normal, region_candidates):
    low = next(r for r in load("intensity.json")["intensities"] if r["code"] == "NORMAL")["stay_min_low"]
    rule = f"`stay_min`이 {low}보다 작은 장소"
    v3 = render_prompts(request_normal, region_candidates, REGION, prompt_version="v3")
    v4 = render_prompts(request_normal, region_candidates, REGION, prompt_version="v4")
    assert rule in v4.system and rule not in v3.system and v4.unresolved == []
    assert v4.user == v3.user  # 보내는 후보와 조건은 같다

    failed = _plan(*[c.place_id for c in region_candidates[:COUNT]])
    res = ValidationResult.model_construct(passed=False, failures=[])
    client = FakeLLMClient(responses=["JSON 아님"] * 3)
    out = replan_plan(request_normal, region_candidates, failed, res, [], client=client, prompt_version="v4")
    assert rule in client.calls[0]["system"] and out.unresolved == []


def test_replan_v2_has_stay_range_and_no_unresolved(request_normal, region_candidates):
    failed = _plan(*[c.place_id for c in region_candidates[:COUNT]])
    res = ValidationResult.model_construct(passed=False, failures=[])
    client = FakeLLMClient(responses=["JSON 아님"] * 3)
    out = replan_plan(request_normal, region_candidates, failed, res, [], client=client, prompt_version="v3")
    assert not out.ok and out.unresolved == []
    sent = client.calls[0]["system"] + client.calls[0]["user"]
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == "NORMAL")
    assert f"{row['stay_min_low']}~{row['stay_min_high']}" in sent  # 범위 자리가 채워졌다
    assert "{{" not in sent


# ---------------------------------------------------------------- 다시 고르기 시간표 (replan v2)


def _failed_with_timeline(region_candidates):
    ids = [c.place_id for c in region_candidates[:COUNT]]
    day = "2027-01-09"
    at = lambda hm: datetime.fromisoformat(f"{day}T{hm}:00+09:00")  # noqa: E731
    items = [
        TimelineItem(kind="STAY", place_id=ids[0], start_at=at("09:30"), end_at=at("10:30"), is_estimate=False),
        TimelineItem(kind="MOVE", from_id=ids[0], to_id=ids[1], mode="bus",
                     start_at=at("10:30"), end_at=at("12:05"), is_estimate=True),
        TimelineItem(kind="STAY", place_id=ids[1], start_at=at("12:05"), end_at=at("13:05"), is_estimate=False),
    ]
    check = ValidationResult(
        passed=False,
        failures=[ValidationFailure(rule="RETURN", place_id=ids[1], message_ko="귀가 시각을 넘긴다", fix_hint="REPLACE_PLACE")],
        timeline=items,
        cost=ValidationCost(transit=0, admission=0, food_estimate=0, total=0, is_estimate=True),
        leave_last_place_by=at("19:10"),
        return_alert_at=at("18:40"),
    )
    return _plan(*ids), check, ids


def test_replan_v3_sends_timetable_with_names_and_validator_times(request_normal, region_candidates):
    failed, check, ids = _failed_with_timeline(region_candidates)
    client = FakeLLMClient(responses=["JSON 아님"] * 3)
    replan_plan(request_normal, region_candidates, failed, check, [], client=client, prompt_version="v3")
    user = client.calls[0]["user"]
    names = {c.place_id: c.name for c in region_candidates}
    assert f"머묾 {names[ids[0]]}: 09:30 도착 ~ 10:30 끝" in user  # 검증 결과의 시각 그대로
    assert f"이동 {names[ids[0]]} → {names[ids[1]]}: 10:30 출발 ~ 12:05 도착" in user
    assert "마지막 장소에서 나와야 하는 시각: 19:10" in user
    assert "{{" not in user + client.calls[0]["system"]


def test_replan_v1_input_is_unchanged_by_timetable(request_normal, region_candidates):
    """v2 세트(course_replan.v1)는 시간표 자리가 없어 입력이 그대로다."""
    failed, check, _ = _failed_with_timeline(region_candidates)
    client = FakeLLMClient(responses=["JSON 아님"] * 3)
    replan_plan(request_normal, region_candidates, failed, check, [], client=client, prompt_version="v2")
    sent = client.calls[0]["user"]
    assert "시간표" not in sent and "09:30" not in sent
    template = (PROMPTS_DIR / "course_replan.v1.md").read_text(encoding="utf-8")
    assert "failed_timetable" not in template


def test_timetable_text_handles_missing_timeline(region_candidates):
    from app.agent.replan import timetable_text

    empty = ValidationResult.model_construct(passed=False, failures=[])
    assert timetable_text(empty, {}) == "(시간표 없음)"


def test_planner_has_late_start_rule_without_hardcoded_hours():
    text = (PROMPTS_DIR / prompt_set().planner_file).read_text(encoding="utf-8")
    assert "always_open: true" in text and "출발이 점심 시간대({{lunch_start}}~{{lunch_end}}) 이후" in text
    assert "야경" in text and text.count("서로 다르게") >= 1


# ---------------------------------------------------------------- 평균·실패 상세


def _fake_row(cid, expect, passed, ok, rounds, replans, fails, elapsed=10.0, **kw):
    base = {
        "id": cid, "expect": expect, "passed_plans": passed, "ok": ok, "rounds": rounds, "replans": replans,
        "elapsed_sec": elapsed, "stay_out_of_range": 0, "food_2plus_plans": 0, "night_before_sunset": 0,
        "night_stops": 0, "fail_counts": fails, "same_last_max": 1, "prompt_version": "vX",
    }
    return {**base, **kw}


def test_average_runs_and_exclusion(dev_run):
    r1 = [_fake_row("dev01", "pass", 3, True, 1, 0, {}), _fake_row("dev06", "fail", 0, False, 3, 6, {"BUDGET": 9})]
    r2 = [_fake_row("dev01", "pass", 2, False, 3, 4, {"HOURS": 3}, elapsed=20.0),
          _fake_row("dev06", "fail", 0, False, 3, 6, {"BUDGET": 7})]
    avg = dev_run.average_runs([r1, r2], exclude=("dev06",))
    assert avg["per_case"]["dev01"]["passed_plans"] == 2.5 and avg["per_case"]["dev01"]["elapsed_sec"] == 15.0
    assert avg["per_case"]["dev01"]["full_pass_runs"] == 1
    assert avg["all"]["passed_plans"] == 2.5 and avg["all"]["fail_counts"] == {"BUDGET": 8.0, "HOURS": 1.5}
    assert avg["without"]["fail_counts"] == {"HOURS": 1.5}  # 불가능 조건을 뺀 실패 이유
    assert avg["all"]["full_pass_runs"] == 0.5 and avg["all"]["max_elapsed"] == 15.0


def test_render_average_compare_shows_both_scopes(dev_run):
    a = [[_fake_row("dev01", "pass", 3, True, 1, 0, {}), _fake_row("dev06", "fail", 0, False, 3, 6, {"BUDGET": 9})]]
    b = [[_fake_row("dev01", "pass", 3, True, 1, 0, {"HOURS": 1}), _fake_row("dev06", "fail", 0, False, 3, 6, {})]]
    text = dev_run.render_average_compare(a, b, "v2", "v3")
    assert "dev06 뺌" not in text and "dev06" in text  # dev06·dev10 뺀 줄 이름은 'dev06·dev10 뺌'
    assert "dev06·dev10 뺌" in text and "전체 10조건" in text
    assert "BUDGET×9.0" in text and "HOURS×1.0" in text


def test_failure_details_name_the_failed_place_and_reason(dev_run):
    trace = [
        {"passed": False, "stops": [{"place_id": "p1", "name": "갑사", "stay_min": 60}],
         "failures": [{"rule": "HOURS", "place_id": "p1", "message_ko": "갑사는 17:00에 닫는다", "fix_hint": "REORDER"}]},
        {"passed": False, "stops": [{"place_id": "p1", "name": "갑사", "stay_min": 60}],
         "failures": [{"rule": "HOURS", "place_id": "p1", "message_ko": "갑사는 17:00에 닫는다", "fix_hint": "REORDER"}]},
        {"passed": True, "stops": [], "failures": []},
    ]
    d = dev_run.failure_details(trace)
    assert d == [{"rule": "HOURS", "place": "갑사", "message_ko": "갑사는 17:00에 닫는다", "n": 2}]


def test_shared_places_are_counted_and_old_results_still_compare(
    dev_run, request_normal, region_candidates, monkeypatch
):
    monkeypatch.setenv("LLM_MODEL", "fake")
    new, _ = _row(dev_run, request_normal, region_candidates)
    assert new["shared_all"] == 0 and new["spare_used"] == 0
    old = {k: v for k, v in new.items() if k not in ("shared_all", "spare_used")}
    assert dev_run.summary([old])["shared_all"] == "-" and dev_run.summary([new])["shared_all"] == 0
    assert "예비 사용" in dev_run.render_compare([old], [new], "전", "후")
    assert "| 예비 사용 | - | 0.0 |" in dev_run.render_average_compare([[old]], [[new]], "전", "후")
