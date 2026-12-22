# ruff: noqa: E501
"""eval/cases.json(홀드아웃)의 모양과 eval/run.py의 판정·표·안전장치 테스트. 가짜 LLM·가짜 도구, 네트워크·DB 없음."""

import importlib.util
import json
import re
from collections import Counter
from datetime import date, timedelta

import pytest

from app.agent.llm import FakeLLMClient
from app.agent.prompt import DEFAULT_PROMPT_VERSION
from app.paths import REPO_ROOT
from tests.agent.conftest import answer, disjoint_plans
from tests.agent.fake_tools import FakeTools

REGIONS = ["대전", "공주", "세종", "부여", "청주"]
LOW_BUDGET = 15000  # 이 이하를 저예산으로 센다 (테스트 기준)
FIRST, LAST = date(2026, 12, 23), date(2027, 1, 31)


def _load_run():
    spec = importlib.util.spec_from_file_location("eval_run", REPO_ROOT / "eval" / "run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RUN = _load_run()


@pytest.fixture(scope="module")
def run_mod():
    return RUN


def _load(name: str) -> list[dict]:
    return json.loads((REPO_ROOT / "eval" / name).read_text(encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return _load("cases.json")


@pytest.fixture(scope="module")
def dev_cases() -> list[dict]:
    return _load("dev_cases.json")


def _d(c: dict) -> date:
    return date.fromisoformat(c["trip_date"])


# ---------------------------------------------------------------- cases.json 모양


def test_cases_shape_matches_dev_cases(cases, dev_cases):
    assert len(cases) == 20 and len({c["id"] for c in cases}) == 20
    assert all(set(c) == set(dev_cases[0]) for c in cases)  # 칸이 dev_cases.json과 같다
    assert {c["expect"] for c in cases} <= {"pass", "fail", "none"}
    assert all(c["why"].strip() for c in cases)


def test_regions_intensity_reveal_are_spread(cases):
    by_region = Counter(c["region"] for c in cases)
    assert by_region == {r: 4 for r in REGIONS}
    assert set(Counter(c["intensity"] for c in cases)) == {"HARD", "NORMAL", "RELAXED"}
    assert min(Counter(c["intensity"] for c in cases).values()) >= 3
    assert set(Counter(c["reveal_mode"] for c in cases)) == {"FULL", "PARTIAL", "RANDOM"}
    assert min(Counter(c["reveal_mode"] for c in cases).values()) >= 3


def test_dates_cover_monday_holiday_next_day_weekend_weekday(cases):
    dates = [_d(c) for c in cases]
    assert all(FIRST <= d <= LAST for d in dates)
    assert sum(1 for d in dates if d.weekday() == 0) >= 3
    assert date(2026, 12, 26) in dates and date(2027, 1, 2) in dates  # 공휴일(12/25, 1/1) 다음 날
    assert any(d.weekday() >= 5 for d in dates) and any(d.weekday() < 5 for d in dates)
    holidays = [
        date.fromisoformat(m)
        for m in re.findall(
            r"'(\d{4}-\d{2}-\d{2})'", (REPO_ROOT / "db/seed/holidays.sql").read_text(encoding="utf-8")
        )
    ]
    assert {h + timedelta(days=1) for h in holidays} <= set(dates)  # seed의 공휴일마다 다음 날이 있다


def test_budget_and_expect_counts(cases):
    assert sum(1 for c in cases if c["budget_per_person"] <= LOW_BUDGET) >= 3
    expect = Counter(c["expect"] for c in cases)
    assert 4 <= expect["fail"] + expect["none"] <= 6
    assert expect["pass"] == 20 - expect["fail"] - expect["none"]
    assert all(c["depart"] < c["return_by"] for c in cases)


def test_no_overlap_with_dev_cases_or_seed_examples(cases, dev_cases):
    def key(c):
        return (c["region"], c["trip_date"], c["budget_per_person"], c["depart"], c["return_by"])

    assert not {key(c) for c in cases} & {key(c) for c in dev_cases}
    assert not {(c["region"], c["trip_date"]) for c in cases} & {
        (c["region"], c["trip_date"]) for c in dev_cases
    }
    assert not {c["seed"] for c in cases} & {c["seed"] for c in dev_cases}
    seed_checks = set()
    for name in ("example_courses.json", "example_courses_v1.json"):
        for ex in json.loads((REPO_ROOT / "db" / "seed" / name).read_text(encoding="utf-8"))["courses"]:
            seed_checks.add((ex["region"], ex["check"]["date"]))
    assert not {(c["region"], c["trip_date"]) for c in cases} & seed_checks


def test_none_cases_budget_is_below_round_trip_fare(cases):
    """expect=none인 조건은 예산이 그 지역 왕복 교통비 최저값보다 적다 (db/seed/transit_timetable.json의 요금)."""
    table = json.loads((REPO_ROOT / "db/seed/transit_timetable.json").read_text(encoding="utf-8"))
    floor = {}
    for r in table:
        fares = [d["fare"] for d in r["departures"] if d.get("fare")]
        if fares:
            floor[(r["region"], r["direction"])] = min(fares)
    nones = [c for c in cases if c["expect"] == "none"]
    assert nones
    for c in nones:
        go = floor[(c["region"], "가는 편")]
        back = floor.get((c["region"], "오는 편"), go)  # 부여 오는 편은 요금 칸이 없어 가는 편과 같게 본다
        assert c["budget_per_person"] < go + back, c["id"]


# ---------------------------------------------------------------- 판정


@pytest.mark.parametrize(
    ("expect", "ok", "rechecked", "got", "match"),
    [
        ("pass", True, 3, "pass", True),
        ("pass", False, 2, "partial", False),
        ("pass", True, 2, "mismatch", False),  # ok라고 했지만 다시 검증이 3개를 못 채움
        ("fail", False, 2, "partial", True),  # 1~2개가 통과해도 fail
        ("fail", False, 0, "none", True),
        ("fail", True, 3, "pass", False),
        ("none", False, 0, "none", True),
        ("none", False, 1, "partial", False),
        ("any", False, 0, "none", None),
    ],
)
def test_judge(run_mod, expect, ok, rechecked, got, match):
    assert run_mod.judge(expect, ok, rechecked) == (got, match)


# ---------------------------------------------------------------- 안전장치


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    """main()이 .env를 읽어 실제 값이 다른 테스트로 새지 않게 한다."""
    monkeypatch.setattr(RUN, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(RUN, "database_url", lambda: None)


def _args(run_mod, argv):
    import argparse

    ap = argparse.Namespace(real=False, holdout=False, cases=str(run_mod.CASES_FILE))
    for a in argv:
        setattr(ap, a.lstrip("-"), True)
    return ap


def test_gate_blocks_real_holdout_without_flag(run_mod):
    assert run_mod.gate(_args(run_mod, [])) is None  # 가짜 LLM 기본
    assert "--holdout" in run_mod.gate(_args(run_mod, ["--real"]))
    assert run_mod.gate(_args(run_mod, ["--real", "--holdout"])) is None
    dev = _args(run_mod, ["--real"])
    dev.cases = str(REPO_ROOT / "eval" / "dev_cases.json")
    assert run_mod.gate(dev) is None  # 개발용 조건은 --holdout 없이 된다


def test_real_without_holdout_never_touches_llm(run_mod, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("LLM 설정을 건드리면 안 된다")

    monkeypatch.setattr(run_mod, "get_client", boom)
    monkeypatch.setattr(run_mod.dev_run, "check_llm", boom)
    assert run_mod.main(["--real"]) == 2
    assert "LLM은 부르지 않았다" in capsys.readouterr().out


# ---------------------------------------------------------------- 한 조건 돌리기


@pytest.fixture
def case():
    return {
        "id": "t01",
        "region": "공주",
        "male_count": 1,
        "female_count": 1,
        "budget_per_person": 30000,
        "trip_date": "2026-12-23",
        "depart": "09:00",
        "return_by": "21:00",
        "intensity": "NORMAL",
        "reveal_mode": "FULL",
        "seed": 1,
        "expect": "pass",
        "why": "테스트",
    }


def _build_factory(run_mod, case, candidates, calls=None):
    def build(conn, request, *, region=None):
        assert conn is None and region == case["region"]
        if calls is not None:
            calls.append(request)
        return FakeTools(request=request, candidates=candidates)

    return build


def test_run_one_llm_rechecks_with_fresh_tools(run_mod, case, region_candidates):
    built: list = []
    build = _build_factory(run_mod, case, region_candidates, built)
    row = run_mod.run_one(
        case, "llm", "v3", lambda cands, c: run_mod.CaseFakeLLM(cands, c["intensity"]), build=build
    )
    assert row["status"] == "ok" and row["method"] == "llm"
    assert row["ok"] and row["got"] == "pass" and row["match"] is True and row["recheck_passed"] == 3
    assert row["invented_final"] == 0 and row["invented_mid"] == 0 and row["mismatch"] is False
    assert len(built) == 2  # 만들 때 한 번, 다시 검증할 때 새로 한 번


def _timed_tools(case_request_, candidates):
    """아침 10시에 첫 차가 떠나고 저녁 8시에 닿는 마지막 차가 있는 도구 (고른 시각 09:00~21:00과 다르다)."""
    from datetime import time as dtime

    from app.repo.places import Departure, TransitRoute

    def route(direction, at):
        return TransitRoute(
            region="공주", direction=direction, mode="bus", from_terminal="a", to_terminal="b", minutes=60,
            fare=1000, fare_is_estimate=False, first_departure=None, last_departure=None,
            last_departure_next_day=False, departures=(Departure(at=dtime(*at)),),
        )

    tools = FakeTools(request=case_request_, candidates=candidates)
    tools.data.outbound = route("가는 편", (10, 0))
    tools.data.inbound = route("오는 편", (19, 0))
    return tools


def test_run_one_gives_ai_the_ridden_times_but_rechecks_with_the_chosen_times(
    run_mod, case, region_candidates, monkeypatch
):
    seen: dict = {}
    real_run = run_mod.run_generation

    def spy(request, tools, **kw):
        seen.update(request=request, tools_request=tools.request, kw=kw, cands=tools.list_candidates(request))
        return real_run(request, tools, **kw)

    monkeypatch.setattr(run_mod, "run_generation", spy)
    built: list = []

    def build(conn, request, *, region=None):
        tools = _timed_tools(request, region_candidates)
        built.append(tools)
        return tools

    row = run_mod.run_one(
        case, "llm", "v3", lambda cands, c: run_mod.CaseFakeLLM(cands, c["intensity"]), build=build
    )
    chosen = run_mod.dev_run.case_request(case)
    assert [seen["request"].depart_after.hour, seen["request"].return_by.hour] == [10, 20]  # AI에는 실제 차 시각
    assert seen["tools_request"] == seen["request"]  # 후보를 부르는 도구도 같은 조건을 받는다
    assert len(seen["cands"]) == len(region_candidates)
    assert len(built) == 2 and all(t.request == chosen for t in built)  # 만든 도구도 다시 검증 도구도 고른 시각
    assert built[1].validated and row["recheck_passed"] == 3 and row["got"] == "pass"  # 다시 검증은 고른 시각 도구


def test_run_one_stub_gets_the_chosen_times(run_mod, case, region_candidates, monkeypatch):
    got: dict = {}
    real = run_mod.stub_generate_courses

    def spy(request, tools):
        got["request"] = request
        return real(request, tools)

    monkeypatch.setattr(run_mod, "stub_generate_courses", spy)
    build = lambda conn, request, *, region=None: _timed_tools(request, region_candidates)  # noqa: E731
    run_mod.run_one(case, "stub", "v3", lambda cands, c: None, build=build)
    assert got["request"] == run_mod.dev_run.case_request(case)  # 서버처럼 고른 시각 그대로


def test_run_one_concurrent_flag_reaches_the_pipeline(run_mod, case, region_candidates, monkeypatch):
    flags: list = []
    real_run = run_mod.run_generation

    def spy(request, tools, **kw):
        flags.append(kw["concurrent_replan"])
        return real_run(request, tools, **kw)

    monkeypatch.setattr(run_mod, "run_generation", spy)
    build = _build_factory(run_mod, case, region_candidates)
    fake = lambda cands, c: run_mod.CaseFakeLLM(cands, c["intensity"])  # noqa: E731
    run_mod.run_one(case, "llm", "v3", fake, build=build)
    run_mod.run_one(case, "llm", "v3", fake, build=build, concurrent=True)
    assert flags == [False, True]


def test_recording_client_counts_correctly_from_many_threads(run_mod):
    import threading

    reply = json.dumps({"plan": {"stops": [{"place_id": "x"}, {"place_id": "ok"}]}})

    class Inner:
        def complete(self, system, user, **kw):
            return reply

    client = run_mod.RecordingClient(Inner(), {"ok"})

    def work():
        for _ in range(500):
            client.complete("s", "u")

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert client.invented == 8 * 500


def test_run_one_counts_invented_places_the_llm_made_midway(run_mod, case, region_candidates):
    bad = disjoint_plans(region_candidates, "공주", 4)
    bad[0]["stops"][0]["place_id"] = "not-in-pool"
    client = FakeLLMClient(responses=[answer(bad), answer(disjoint_plans(region_candidates, "공주", 4))])
    build = _build_factory(run_mod, case, region_candidates)
    row = run_mod.run_one(case, "llm", "v3", lambda cands, c: client, build=build)
    assert row["invented_mid"] == 1  # 걸러지기 전에 낸 후보 밖 장소
    assert row["invented_final"] == 0 and row["got"] == "pass"


def test_run_one_stub_has_no_replan_count(run_mod, case, region_candidates):
    build = _build_factory(run_mod, case, region_candidates)
    row = run_mod.run_one(case, "stub", "v3", lambda cands, c: None, build=build)
    assert row["status"] == "ok" and row["method"] == "stub"
    assert row["replans"] is None and row["invented_mid"] is None  # 뜻이 다른 숫자는 비워 둔다
    assert row["invented_final"] == 0


def test_run_one_error_keeps_only_the_kind(run_mod, case):
    def build(conn, request, *, region=None):
        raise RuntimeError("postgresql://user:secret@host/db")

    row = run_mod.run_one(case, "llm", "v3", lambda cands, c: None, build=build)
    assert row["status"] == "error" and row["error"] == "RuntimeError"
    assert row["match"] is False and row["got"] == "error"  # 기대와 같은 결과로 세지 않는다
    assert "secret" not in json.dumps(row, ensure_ascii=False)


def test_one_error_does_not_stop_the_others(run_mod, case, region_candidates):
    good = _build_factory(run_mod, case, region_candidates)
    rows = []
    for i in range(3):

        def build(conn, request, *, region=None, i=i):
            if i == 1:
                raise ValueError("x")
            return good(conn, request, region=region)

        rows.append(
            run_mod.run_one(
                case, "llm", "v3", lambda cands, c: run_mod.CaseFakeLLM(cands, c["intensity"]), build=build
            )
        )
    s = run_mod.summarize(rows)
    assert [r["status"] for r in rows] == ["ok", "error", "ok"]
    assert s["errors"] == 1 and s["passed"] == 2 and s["match"] == 2 and s["judged"] == 3
    assert s["errors_by_kind"] == {"ValueError": 1}


# ---------------------------------------------------------------- 집계·표


def _row(expect, got, *, ok=None, replans=1, rid="x", method="llm", **kw):
    ok = got == "pass" if ok is None else ok
    _, match = RUN.judge(expect, ok, {"pass": 3, "partial": 1, "none": 0, "mismatch": 2}[got])
    row = {
        "id": rid,
        "region": "대전",
        "method": method,
        "status": "ok",
        "error": None,
        "expect": expect,
        "got": got,
        "match": match,
        "ok": ok,
        "recheck_passed": {"pass": 3, "partial": 1, "none": 0, "mismatch": 2}[got],
        "mismatch": False,
        "invented_final": 0,
        "invented_mid": 0 if replans is not None else None,
        "rounds": 2,
        "replans": replans,
        "llm_calls": 2,
        "fail_counts": {"HOURS": 2},
        "reason": None,
        "elapsed_sec": 4.0,
    }
    row.update(kw)
    return row


def test_summarize_and_compare_table(run_mod):
    rows = [
        _row("pass", "pass", rid="a"),
        _row("pass", "partial", rid="b", reason="NO_PASS"),
        _row("fail", "none", rid="c", reason="NO_PASS"),
        _row("none", "none", rid="d", reason="NO_PASS"),
    ]
    s = run_mod.summarize(rows)
    assert (s["cases"], s["passed"], s["match"], s["judged"]) == (4, 1, 3, 4)
    assert (s["made_three"], s["made_three_pass_rows"], s["pass_rows"]) == (1, 1, 2)
    assert (
        s["avg_replans"] == 1.0
        and s["fail_counts"] == {"HOURS": 8}
        and s["fail_counts_pass_rows"] == {"HOURS": 4}
    )
    stub = run_mod.summarize([_row("pass", "pass", rid="a", method="stub", replans=None)])
    table = run_mod.compare_table(s, stub)
    assert "1/4 (25%)" in table and "3/4 (75%)" in table  # 통과 수/전체, 기대와 같은 결과 수/전체
    assert "1/2 (50%)" in table  # 기대 pass 조건만 기준 분모
    replan_line = next(line for line in table.splitlines() if line.startswith("| 평균 다시 고른 횟수"))
    assert "1.0" in replan_line and "해당 없음" in replan_line  # 뜻이 다른 숫자는 나란히 두지 않는다


def test_parse_compare_reads_numbers_from_the_file_only(run_mod):
    c = run_mod.parse_compare(run_mod.COMPARE_FILE.read_text(encoding="utf-8"))
    assert c["totals"][0][1:] == ["v2", "v3"]
    assert ["3개 통과한 건수(10건 중)", "5.5", "6.0"] in c["totals"]
    assert c["fails"][0][1:] == ["v2", "v3"] and len(c["fails"]) == 3


# ---------------------------------------------------------------- 보고서


def _meta(**kw):
    m = {
        "stamp": "2026-12-22 15:00:00 KST",
        "prompt_version": "v3",
        "llm": "fake",
        "model": None,
        "db": "fake",
        "cases_name": "cases.json",
        "complete": True,
        "cases_run": 2,
        "cases_total": 2,
        "server_conditions": True,
        "concurrent_replan": False,
    }
    m.update(kw)
    return m


def test_fake_section_is_marked_and_header_stays_unmeasured(run_mod, tmp_path, cases):
    llm = [_row("pass", "pass", rid=f"r{i}") for i in range(2)]
    stub = [_row("pass", "pass", rid=f"r{i}", method="stub", replans=None) for i in range(2)]
    section = run_mod.render_section(_meta(), cases[:2], llm, stub)
    assert "가짜 LLM 결과, 발표에 쓰지 않음" in section
    assert "모델 표시 | 가짜" in section and "DB 표시 | 가짜" in section and "cases.json" in section
    report = tmp_path / "report.md"
    run_mod.update_report(section, report, tmp_path, run_mod.COMPARE_FILE)
    text = report.read_text(encoding="utf-8")
    assert text.index("README에 옮길 표") < text.index("가짜 LLM 결과, 발표에 쓰지 않음")  # 표가 맨 위
    assert "아직 재지 않음" in text.split(run_mod.END)[0]  # 가짜 결과는 맨 위 표를 채우지 않는다


def test_header_fills_only_from_real_llm_real_db_full_run(run_mod, tmp_path):
    llm = [_row("pass", "pass", rid=f"r{i}", replans=0) for i in range(2)]
    stub = [_row("pass", "partial", rid=f"r{i}", method="stub", replans=None) for i in range(2)]

    def save(name, **meta):
        (tmp_path / name).write_text(
            json.dumps({"meta": _meta(**meta), "rows": {"llm": llm, "stub": stub}}, ensure_ascii=False),
            encoding="utf-8",
        )

    save("run_cases_v3_fake_1.json")  # 가짜 LLM
    save("run_cases_v3_real_2.json", llm="real", db="fake")  # 가짜 DB
    save("run_cases_v3_real_3.json", llm="real", db="real", complete=False)  # 일부만
    save("run_cases_v3_real_4.json", llm="real", db="real", cases_name="dev_cases.json")  # 다른 조건 파일
    assert run_mod.qualifying_runs(tmp_path) == {}
    assert "아직 재지 않음" in run_mod.render_header(tmp_path)
    save("run_cases_v3_real_4b.json", llm="real", db="real", cases_run=2, cases_total=20)  # 20개 중 2개만
    assert run_mod.qualifying_runs(tmp_path) == {}
    llm_err = [llm[0], {**llm[1], "status": "error"}]
    (tmp_path / "run_cases_v3_real_4c.json").write_text(
        json.dumps({"meta": _meta(llm="real", db="real"), "rows": {"llm": llm_err, "stub": stub}}),
        encoding="utf-8",
    )  # 실행 오류가 섞인 실행
    assert run_mod.qualifying_runs(tmp_path) == {}
    save("run_cases_v3_real_4d.json", llm="real", db="real", server_conditions=False)  # 조건을 맞추기 전에 잰 실행
    assert run_mod.qualifying_runs(tmp_path) == {}
    save("run_cases_v3_real_5.json", llm="real", db="real", model="m")
    got = run_mod.qualifying_runs(tmp_path)
    assert list(got) == ["v3"]
    header = run_mod.render_header(tmp_path)
    assert "아직 재지 않음" not in header
    assert "LLM 방식 (v3) | 2/2 (100%)" in header and "예비 방식(코드만) | 0/2 (0%)" in header


def test_report_says_which_conditions_were_measured(run_mod, tmp_path, cases):
    llm = [_row("pass", "pass", rid="a")]
    real = run_mod.render_section(_meta(llm="real", model="m", db="real", concurrent_replan=True), cases[:1], llm, [])
    assert "서버와 같은 조건(실제 차 시각, 동시 다시 고르기)" in real
    old = run_mod.render_section(_meta(server_conditions=False), cases[:1], llm, [])
    assert "이 조건을 맞추기 전에 잰 값" in old
    compare = tmp_path / "compare.md"
    compare.write_text("v2 vs v3\n\n| 합계 | v2 | v3 |\n|---|---|---|\n| 통과 | 1 | 2 |\n", encoding="utf-8")
    assert "이 조건을 맞추기 전에 잰 값" in run_mod.render_header(tmp_path, compare)


def test_report_accumulates_runs_below_a_fresh_header(run_mod, tmp_path, cases):
    llm = [_row("pass", "pass", rid="a")]
    report = tmp_path / "report.md"
    for v in ("v2", "v3"):
        run_mod.update_report(
            run_mod.render_section(_meta(prompt_version=v), cases[:1], llm, []),
            report,
            tmp_path,
            run_mod.COMPARE_FILE,
        )
    text = report.read_text(encoding="utf-8")
    assert text.count(run_mod.START) == 1 and text.count(run_mod.RUNS) == 1
    assert text.index("프롬프트 v2 · cases.json") < text.index("프롬프트 v3 · cases.json")  # 아래로 쌓인다


def test_main_fake_mode_runs_to_the_end_without_real_llm(run_mod, monkeypatch, tmp_path, region_candidates):
    def boom(*a, **k):
        raise AssertionError("가짜 모드에서 실제 LLM 설정을 부르면 안 된다")

    monkeypatch.setattr(run_mod, "get_client", boom)
    monkeypatch.setattr(run_mod.dev_run, "check_llm", boom)
    monkeypatch.setattr(run_mod.dev_run, "db_line", lambda: "DB: 가짜 장소 14곳 (테스트)")
    monkeypatch.setattr(run_mod, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(run_mod, "REPORT_FILE", tmp_path / "report.md")
    monkeypatch.setenv("LLM_MODEL", "some-real-model")  # .env에 실제 모델이 있는 상황
    monkeypatch.setenv("LLM_API_KEY", "x")

    def build(conn, request, *, region=None):
        return FakeTools(request=request, candidates=[c for c in region_candidates])

    monkeypatch.setattr(run_mod, "build_tools", build)
    assert run_mod.main(["--case", "ho05", "--case", "ho06"]) == 0
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "가짜 LLM 결과, 발표에 쓰지 않음" in text and "ho05" in text and "ho06" in text
    saved = list(tmp_path.glob(f"run_cases_{DEFAULT_PROMPT_VERSION}_fake_*.json"))
    assert len(saved) == 1 and json.loads(saved[0].read_text(encoding="utf-8"))["meta"]["complete"] is False


def test_real_holdout_without_database_url_stops_before_llm(run_mod, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("LLM을 부르면 안 된다")

    monkeypatch.setattr(run_mod, "get_client", boom)
    monkeypatch.setattr(run_mod.dev_run, "check_llm", boom)
    monkeypatch.setattr(run_mod, "build_tools", boom)
    monkeypatch.setattr(
        run_mod.dev_run, "db_line", lambda: "DB: 가짜 장소 14곳 (DATABASE_URL이 없어 실제 DB가 아니다)"
    )
    assert run_mod.main(["--real", "--holdout"]) == 2
    out = capsys.readouterr().out
    assert "DATABASE_URL" in out and "LLM은 부르지 않았다" in out


def test_db_gate_only_applies_to_real_holdout(run_mod, monkeypatch):
    monkeypatch.setattr(run_mod, "database_url", lambda: None)
    assert run_mod.db_gate(_args(run_mod, ["--real", "--holdout"])) is not None
    assert run_mod.db_gate(_args(run_mod, [])) is None  # 가짜 LLM은 가짜 DB여도 된다
    monkeypatch.setattr(run_mod, "database_url", lambda: "postgresql://x")
    assert run_mod.db_gate(_args(run_mod, ["--real", "--holdout"])) is None
