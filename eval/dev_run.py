r"""테스트 조건(eval/dev_cases.json)마다 코스 만들기를 실제 도구·실제 LLM으로 돌리고 표로 보여 준다.

  .venv\Scripts\python eval/dev_run.py --prompt-version v2
  .venv\Scripts\python eval/dev_run.py --prompt-version v3 --case dev03
  .venv\Scripts\python eval/dev_run.py --compare eval/results/a.json eval/results/b.json

- 도구는 app.services.tools.build_tools(None, request, region=조건의 지역). DATABASE_URL이 있으면 실제 DB(읽기만),
  없으면 가짜 장소 14곳으로 돈다. 첫 줄에 어느 쪽인지 찍는다. 주소·키는 찍지 않는다.
- LLM_MODEL이 비었거나 fake, LLM_API_KEY나 LLM_MAX_OUTPUT_TOKENS가 비었으면 멈춘다 (가짜 LLM으로 대신하지 않는다).
- 호출은 run_generation(request, tools, prompt_version=...). 결과는 .result, 기록은 .log.
  실패 이유는 마지막 결과만 보지 않고 log.trace(처음 시도 실패 포함)에서 rule별로 센다.
- 시각은 검증 결과의 timeline을 읽기만 한다. 직접 계산하지 않는다. 숫자는 rules.json·intensity.json에서 읽는다.
- 서버와 같은 조건: AI에 줄 출발·귀가 시각은 서버 generate.py의 _for_ai로 맞추고(for_ai), 떨어진 코스는
  서버처럼 동시에 다시 고른다(concurrent_replan). 다시 검증은 사용자가 고른 원래 시각으로 만든 도구로 한다.
- DB에는 쓰지 않는다. 결과는 eval/results/에 json과 md로 저장한다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

from agent_io import GenerateRequest  # noqa: E402
from app.agent.llm import FakeLLMClient, LLMError, get_client, max_output_tokens  # noqa: E402
from app.agent.pipeline import overlap_ratio, run_generation  # noqa: E402
from app.agent.planner import food_category  # noqa: E402
from app.agent.prompt import DEFAULT_PROMPT_VERSION, PROMPT_SETS, prompt_set, sunset_time  # noqa: E402
from app.clock import KST  # noqa: E402
from app.config import load, rules  # noqa: E402
from app.errors import MESSAGES  # noqa: E402
from app.services.generate import _for_ai  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

CASES_FILE = REPO_ROOT / "eval" / "dev_cases.json"
RESULTS_DIR = REPO_ROOT / "eval" / "results"
STRINGS_KO = REPO_ROOT / "apps" / "android" / "app" / "src" / "main" / "res" / "values" / "strings.xml"
STRINGS_EN = REPO_ROOT / "apps" / "android" / "app" / "src" / "main" / "res" / "values-en" / "strings.xml"
NIGHT_WORD = "야경"
SERVER_LIKE = "서버와 같은 조건(실제 차 시각, 동시 다시 고르기)"
NOTE_RULE = "NOTE"  # 검증 규칙이 아닌 이유: 통과했지만 다른 코스와 겹침, 검증기 오류


# ---------------------------------------------------------------- 입력


def load_cases(path: Path = CASES_FILE) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def case_request(case: dict[str, Any]) -> GenerateRequest:
    d = case["trip_date"]
    return GenerateRequest(
        male_count=case["male_count"],
        female_count=case["female_count"],
        budget_per_person=case["budget_per_person"],
        trip_date=datetime.fromisoformat(d).date(),
        depart_after=datetime.fromisoformat(f"{d}T{case['depart']}:00+09:00"),
        return_by=datetime.fromisoformat(f"{d}T{case['return_by']}:00+09:00"),
        intensity=case["intensity"],
        reveal_mode=case["reveal_mode"],
        seed=case["seed"],
    )


def for_ai(request: GenerateRequest, tools: Any) -> tuple[GenerateRequest, Any]:
    """AI에 줄 (조건, 도구). 서버 generate.py의 _for_ai를 그대로 부른다 (같은 계산을 새로 만들지 않는다).

    출발·귀가 시각만 실제로 탈 차에 맞추고, 검증(tools.data)과 후보 목록은 사용자가 고른 시각 그대로다."""
    return _for_ai(request, tools)


# ---------------------------------------------------------------- 앱에 보여 줄 문구 (이미 있는 것만 읽는다)


def _android_string(path: Path, name: str) -> str | None:
    m = re.search(rf'<string name="{name}">(.*?)</string>', path.read_text(encoding="utf-8"), re.DOTALL)
    return m.group(1).strip() if m else None


def app_messages() -> dict[str, dict[str, str | None]]:
    """실패·예시 코스 대체일 때 앱이 보여 주는 문구. 새로 만들지 않고 서버·앱에 있는 것을 읽는다.

    no_course: 서버 오류 NO_COURSE (apps/api/app/errors.py) — 예시 코스로도 못 채웠을 때.
    fallback: 안드로이드 courses_fallback (values, values-en) — 예시 코스로 대체했을 때.
    """
    _, no_ko, no_en = MESSAGES["NO_COURSE"]
    return {
        "no_course": {"ko": no_ko, "en": no_en},
        "fallback": {
            "ko": _android_string(STRINGS_KO, "courses_fallback"),
            "en": _android_string(STRINGS_EN, "courses_fallback"),
        },
    }


# ---------------------------------------------------------------- 집계 (순수 함수)


def failure_counts(trace: list[dict[str, Any]]) -> dict[str, int]:
    """log.trace 전체(처음 시도 실패 포함)에서 rule별로 센다. 같은 안의 같은 rule은 한 번만."""
    counts: Counter[str] = Counter()
    for t in trace:
        if t["passed"]:
            continue
        rules_in_entry = {f["rule"] for f in t["failures"]}
        if not rules_in_entry and t.get("note"):
            rules_in_entry = {NOTE_RULE}
        counts.update(rules_in_entry)
    return dict(counts)


def failure_details(trace: list[dict[str, Any]], top: int = 5) -> list[dict[str, Any]]:
    """전 시도에서 가장 많이 나온 실패 (rule, 장소 이름, 검증 엔진 문장). 검증 결과를 그대로 옮긴다."""
    c: Counter[tuple[str, str | None, str]] = Counter()
    names = {s["place_id"]: s["name"] for t in trace for s in t["stops"]}
    for t in trace:
        if t["passed"]:
            continue
        for f in t["failures"]:
            c[(f["rule"], names.get(f["place_id"]), f["message_ko"])] += 1
    return [
        {"rule": r, "place": p, "message_ko": m, "n": n} for (r, p, m), n in c.most_common(top)
    ]


def final_failure_rules(failures: list[Any]) -> list[str]:
    """PlanResult.failures(마지막 라운드)의 rule 목록 (중복 없이, 많은 순)."""
    c = Counter(f.rule for v in failures for f in v.failures)
    return [r for r, _ in c.most_common()]


def stay_out_of_range(plans: list[Any], intensity: str, short: dict[str, int] | None = None) -> int:
    """머무는 시간이 규칙 밖인 곳 수. short(장소 → 후보의 stay_min)를 주면 범위보다 짧은 장소는 그 값이어야 맞다 (v4)."""
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == intensity)
    low, high = row["stay_min_low"], row["stay_min_high"]

    def fits(s: Any) -> bool:
        own = (short or {}).get(s.place_id)
        return s.stay_min == own if own is not None and own < low else low <= s.stay_min <= high

    return sum(1 for p in plans for s in p.stops if not fits(s))


def food_heavy_plans(plans: list[Any], cands: dict[str, Any]) -> int:
    """맛집·카페가 2곳 이상인 코스 수."""
    food = food_category()
    return sum(1 for p in plans if sum(1 for s in p.stops if food in cands[s.place_id].categories) >= 2)


def same_last_group(plans: list[Any]) -> int | None:
    """마지막 장소가 같은 코스의 최대 묶음 크기 (1=모두 다름, 3=세 코스가 같은 곳). 코스가 2개 미만이면 None."""
    if len(plans) < 2:
        return None
    return max(Counter(p.stops[-1].place_id for p in plans).values())


def overlap_stats(plans: list[Any]) -> dict[str, Any]:
    ids = [s.place_id for p in plans for s in p.stops]
    pairs = [overlap_ratio(a, b) for i, a in enumerate(plans) for b in plans[i + 1 :]]
    return {
        "places_total": len(ids),
        "places_unique": len(set(ids)),
        "max_pair_ratio": round(max(pairs), 2) if pairs else 0.0,
    }


def places_in_all(plans: list[Any], cands: dict[str, Any]) -> int:
    """코스 3개에 모두 나온 장소 수 (맛집·카페는 뺀다). 코스가 3개가 아니면 0."""
    if len(plans) != 3:
        return 0
    food = food_category()
    common = set.intersection(*[{s.place_id for s in p.stops} for p in plans])
    return sum(1 for i in common if food not in cands[i].categories)


def night_before_sunset(plans: list[Any], checks: list[Any], cands: dict[str, Any], sunset_hm: str) -> tuple[int, int]:
    """(일몰 전에 도착한 야경 장소 수, 야경 장소 수). 도착 시각은 검증 결과 timeline의 STAY 시작이다."""
    wrong = total = 0
    for plan, check in zip(plans, checks, strict=False):
        arrive = {t.place_id: t.start_at for t in check.timeline if t.kind == "STAY"}
        for s in plan.stops:
            if NIGHT_WORD not in cands[s.place_id].name:
                continue
            total += 1
            at = arrive.get(s.place_id)
            if at is not None and at.astimezone(KST).strftime("%H:%M") < sunset_hm:
                wrong += 1
    return wrong, total


def expect_match(expect: str, ok: bool) -> bool | None:
    """pass면 코스 3개, fail이면 3개가 안 나와야 맞다. any는 자동으로 못 가린다(None)."""
    if expect == "pass":
        return ok
    if expect == "fail":
        return not ok
    return None


def make_row(
    case: dict[str, Any], request: GenerateRequest, run: Any, cands: dict[str, Any], elapsed: float,
    rechecked: int | None = None,
) -> dict[str, Any]:
    """rechecked: 사용자가 고른 원래 시각의 새 도구로 다시 검증해 통과한 코스 수.
    주면 통과 수(passed_plans)와 ok를 이 값으로 센다. 없으면 파이프라인이 말한 값 그대로."""
    res, log = run.result, run.log
    plans, checks = res.plans, res.checks
    ok = res.ok if rechecked is None else res.ok and rechecked == len(plans) and len(plans) > 0
    sunset = sunset_time(request.trip_date)
    wrong_night, night_total = night_before_sunset(plans, checks, cands, sunset)
    trace = log.trace
    row: dict[str, Any] = {
        "id": case["id"],
        "region": case["region"],
        "expect": case["expect"],
        "why": case["why"],
        "ok": ok,
        "passed_plans": len(checks) if rechecked is None else rechecked,
        "recheck_mismatch": rechecked is not None and rechecked != len(checks),
        "rounds": res.attempts,
        "replans": sum(1 for t in trace if t["kind"] == "replan"),
        "llm_calls": log.llm_calls,
        "fail_counts": failure_counts(trace),
        # 통과해서 남은 코스 중 방문 순서를 바꾼 것 (route_order): 바꾸기 전후 순서와 이동 시간(분)
        "reorders": [t["reorder"] for t in trace if t.get("reorder") and t["passed"]],
        "fail_details": failure_details(trace),
        "final_fail_rules": final_failure_rules(res.failures),
        "reason": log.reason,
        "reason_ko": log.reason_ko,
        "elapsed_sec": round(elapsed, 1),
        "within_60s": elapsed <= float(rules()["generate_timeout_sec"]),
        "expect_match": expect_match(case["expect"], ok),
        "prompt_version": log.prompt_version,
        "replan_prompt_version": log.replan_prompt_version,
        "model": log.model,
        "seed": log.seed,
        "sunset": sunset,
        "stay_out_of_range": stay_out_of_range(
            plans,
            case["intensity"],
            {i: c.stay_min for i, c in cands.items()} if prompt_set(log.prompt_version).keeps_short_stay else None,
        ),
        "food_2plus_plans": food_heavy_plans(plans, cands),
        "same_last_max": same_last_group(plans),
        "night_before_sunset": wrong_night,
        "night_stops": night_total,
        "overlap": overlap_stats(plans),
        "shared_all": places_in_all(plans, cands),
        "spare_used": sum(1 for t in trace if t.get("spare") == "used"),
        "plans": [
            {
                "title": p.title,
                "stops": [{"name": cands[s.place_id].name, "stay_min": s.stay_min} for s in p.stops],
            }
            for p in plans
        ],
        "messages": None if ok else app_messages(),
    }
    return row


def error_row(case: dict[str, Any], msg: str, elapsed: float) -> dict[str, Any]:
    return {
        "id": case["id"], "region": case["region"], "expect": case["expect"], "why": case["why"],
        "ok": False, "passed_plans": 0, "rounds": 0, "replans": 0, "llm_calls": 0, "fail_counts": {},
        "fail_details": [],
        "final_fail_rules": [], "reason": "RUN_ERROR", "reason_ko": msg, "elapsed_sec": round(elapsed, 1),
        "within_60s": True, "expect_match": expect_match(case["expect"], False), "stay_out_of_range": 0,
        "food_2plus_plans": 0, "same_last_max": None, "night_before_sunset": 0, "night_stops": 0,
        "overlap": {"places_total": 0, "places_unique": 0, "max_pair_ratio": 0.0}, "plans": [],
        "shared_all": 0, "spare_used": 0,
        "messages": app_messages(),
    }


# ---------------------------------------------------------------- 표


def _mark(v: bool | None) -> str:
    return "—" if v is None else ("O" if v else "X")


def _fails(d: dict[str, int]) -> str:
    return ", ".join(f"{k}×{n}" for k, n in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))) or "-"


def total_failures(rows: list[dict[str, Any]]) -> dict[str, int]:
    c: Counter[str] = Counter()
    for r in rows:
        c.update(r["fail_counts"])
    return dict(c)


def total_or_dash(rows: list[dict[str, Any]], key: str) -> Any:
    """rows의 key 합. 이 칸이 없는 옛 결과가 섞이면 "-"."""
    return sum(r[key] for r in rows) if all(key in r for r in rows) else "-"


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    judged = [r for r in rows if r["expect_match"] is not None]
    return {
        "cases": len(rows),
        "full_pass": sum(1 for r in rows if r["ok"]),
        "plans_passed": sum(r["passed_plans"] for r in rows),
        "replans": sum(r["replans"] for r in rows),
        "expect_match": f"{sum(1 for r in judged if r['expect_match'])}/{len(judged)}",
        "over_60s": sum(1 for r in rows if not r["within_60s"]),
        "stay_out_of_range": sum(r["stay_out_of_range"] for r in rows),
        "food_2plus_plans": sum(r["food_2plus_plans"] for r in rows),
        "all_same_last": sum(1 for r in rows if r["same_last_max"] == 3),
        "night_before_sunset": sum(r["night_before_sunset"] for r in rows),
        "night_stops": sum(r["night_stops"] for r in rows),
        "shared_all": total_or_dash(rows, "shared_all"),
        "spare_used": total_or_dash(rows, "spare_used"),
        "fail_counts": total_failures(rows),
    }


def render_table(rows: list[dict[str, Any]], title: str) -> str:
    out = [f"### {title}", ""]
    out.append(
        "| 조건 | 지역 | 기대 | 통과 | 라운드 | 다시 고름 | 실패 이유(전 시도, 코스 수) | 끝 사유 | 시간(초) | 기대 일치 |"
    )
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        t = f"{r['elapsed_sec']}" + ("" if r["within_60s"] else " (60초 넘음)")
        out.append(
            f"| {r['id']} | {r['region']} | {r['expect']} | {r['passed_plans']}/3 | {r['rounds']} | {r['replans']} "
            f"| {_fails(r['fail_counts'])} | {r['reason'] or '-'} | {t} | {_mark(r['expect_match'])} |"
        )
    out += [
        "",
        "| 조건 | 장소 겹침(고유/전체, 최대 쌍) | 체류 범위 밖 | 맛집·카페 2곳+ 코스 "
        "| 마지막 장소 같은 코스 수 | 야경 일몰 전 도착/야경 장소 | 세 코스 모두에 나온 장소(식당 제외) | 예비 사용 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        o = r["overlap"]
        same = "-" if r["same_last_max"] is None else r["same_last_max"]
        out.append(
            f"| {r['id']} | {o['places_unique']}/{o['places_total']} (최대 {o['max_pair_ratio']}) | {r['stay_out_of_range']} "
            f"| {r['food_2plus_plans']} | {same} | {r['night_before_sunset']}/{r['night_stops']} "
            f"| {r.get('shared_all', '-')} | {r.get('spare_used', '-')} |"
        )
    s = summary(rows)
    out += [
        "",
        f"합계: 3개 통과 {s['full_pass']}/{s['cases']}건, 통과한 코스 {s['plans_passed']}개, 다시 고름 {s['replans']}번, "
        f"기대 일치 {s['expect_match']} (any 제외), 60초 넘은 조건 {s['over_60s']}건",
        f"품질: 체류 범위 밖 {s['stay_out_of_range']}곳, 맛집·카페 2곳+ 코스 {s['food_2plus_plans']}개, "
        f"세 코스 마지막 장소 같음 {s['all_same_last']}건, 야경 일몰 전 도착 {s['night_before_sunset']}/{s['night_stops']}",
        f"세 코스 모두에 나온 장소(식당 제외) {s['shared_all']}곳, 예비 사용 {s['spare_used']}번",
        f"실패 이유 합계: {_fails(s['fail_counts'])}",
    ]
    return "\n".join(out)


def render_messages(rows: list[dict[str, Any]]) -> str:
    bad = [r for r in rows if r["messages"]]
    if not bad:
        return ""
    m = bad[0]["messages"]
    ids = ", ".join(r["id"] for r in bad)
    return "\n".join(
        [
            "",
            f"앱 문구 (3개를 못 채운 조건: {ids})",
            f"- 예시 코스로 대체할 때 (courses_fallback): ko \"{m['fallback']['ko']}\" / en \"{m['fallback']['en']}\"",
            f"- 대체도 못 할 때 (NO_COURSE): ko \"{m['no_course']['ko']}\" / en \"{m['no_course']['en']}\"",
        ]
    )


def render_compare(a: list[dict[str, Any]], b: list[dict[str, Any]], la: str, lb: str) -> str:
    bm = {r["id"]: r for r in b}
    out = [
        f"| 조건 | 기대 | {la} 통과 | {lb} 통과 | {la} 라운드/다시 고름 | {lb} 라운드/다시 고름 | {la} 시간 | {lb} 시간 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in a:
        o = bm.get(r["id"])
        if o is None:
            continue
        out.append(
            f"| {r['id']} | {r['expect']} | {r['passed_plans']}/3 | {o['passed_plans']}/3 "
            f"| {r['rounds']}/{r['replans']} | {o['rounds']}/{o['replans']} | {r['elapsed_sec']} | {o['elapsed_sec']} |"
        )
    sa, sb = summary(a), summary(b)
    keys = [
        ("3개 통과 건수", "full_pass"), ("통과한 코스 수", "plans_passed"), ("다시 고름", "replans"),
        ("기대 일치", "expect_match"), ("60초 넘은 조건", "over_60s"), ("체류 범위 밖 곳", "stay_out_of_range"),
        ("맛집·카페 2곳+ 코스", "food_2plus_plans"), ("마지막 장소 세 코스 같음", "all_same_last"),
        ("야경 일몰 전 도착", "night_before_sunset"), ("세 코스 모두에 나온 장소(식당 제외)", "shared_all"),
        ("예비 사용", "spare_used"),
    ]
    out += ["", f"| 합계 | {la} | {lb} |", "|---|---|---|"]
    out += [f"| {name} | {sa[k]} | {sb[k]} |" for name, k in keys]
    out.append(f"| 실패 이유(전 시도) | {_fails(sa['fail_counts'])} | {_fails(sb['fail_counts'])} |")
    return "\n".join(out)


# ---------------------------------------------------------------- 여러 번 돌린 결과의 평균

# 일부러 불가능하게 만든 조건 (기대 fail). 실패 이유를 따로 볼 때 뺀다.
IMPOSSIBLE = ("dev06", "dev10")
AVG_KEYS = ("passed_plans", "rounds", "replans", "elapsed_sec", "stay_out_of_range", "food_2plus_plans",
            "night_before_sunset", "night_stops")


def _avg(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 1) if xs else 0.0


def average_runs(runs: list[list[dict[str, Any]]], exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    """같은 프롬프트로 여러 번 돌린 결과(runs)의 조건별·합계 평균. exclude 조건은 합계와 실패 이유에서 뺀다."""
    ids = [r["id"] for r in runs[0]]
    per_case = {}
    for cid in ids:
        rows = [r for run in runs for r in run if r["id"] == cid]
        d = {k: _avg([r[k] for r in rows]) for k in AVG_KEYS}
        d["expect"] = rows[0]["expect"]
        d["fail_counts"] = {
            rule: round(sum(r["fail_counts"].get(rule, 0) for r in rows) / len(rows), 1)
            for rule in sorted({k for r in rows for k in r["fail_counts"]})
        }
        d["full_pass_runs"] = sum(1 for r in rows if r["ok"])
        d["runs"] = len(rows)
        d["same_last_all"] = sum(1 for r in rows if r["same_last_max"] == 3)
        for k in ("shared_all", "spare_used"):  # 옛 결과에는 없는 칸
            total_k = total_or_dash(rows, k)
            d[k] = total_k if total_k == "-" else total_k / len(rows)
        per_case[cid] = d

    def total(skip: tuple[str, ...]) -> dict[str, Any]:
        use = [per_case[i] for i in ids if i not in skip]
        fails: Counter[str] = Counter()
        for d in use:
            for k, v in d["fail_counts"].items():
                fails[k] += v
        out = {k: round(sum(d[k] for d in use), 1) for k in AVG_KEYS if k != "elapsed_sec"}
        out["full_pass_runs"] = round(sum(d["full_pass_runs"] for d in use) / len(runs), 1)
        out["same_last_all"] = round(sum(d["same_last_all"] for d in use) / len(runs), 1)
        out["fail_counts"] = {k: round(v, 1) for k, v in sorted(fails.items(), key=lambda kv: -kv[1])}
        out["max_elapsed"] = max(d["elapsed_sec"] for d in use)
        for k in ("shared_all", "spare_used"):  # 한 번 돌릴 때의 평균 합
            vals = [d[k] for d in use]
            out[k] = "-" if "-" in vals else round(sum(vals), 1)
        return out

    return {"runs": len(runs), "per_case": per_case, "all": total(()), "without": total(exclude)}


def render_average_compare(a: list[list[dict[str, Any]]], b: list[list[dict[str, Any]]], la: str, lb: str) -> str:
    """a(la)와 b(lb)를 나란히. 숫자는 번 수로 나눈 평균이다."""
    sa, sb = average_runs(a, IMPOSSIBLE), average_runs(b, IMPOSSIBLE)
    out = [
        f"{la}: {sa['runs']}번 평균, {lb}: {sb['runs']}번 평균 (통과는 코스 3개 중 평균 개수)",
        "",
        f"| 조건 | 기대 | {la} 통과 | {lb} 통과 | {la} 라운드/다시 고름 | {lb} 라운드/다시 고름 "
        f"| {la} 시간(초) | {lb} 시간(초) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for cid, x in sa["per_case"].items():
        y = sb["per_case"][cid]
        out.append(
            f"| {cid} | {x['expect']} | {x['passed_plans']}/3 | {y['passed_plans']}/3 "
            f"| {x['rounds']}/{x['replans']} | {y['rounds']}/{y['replans']} | {x['elapsed_sec']} | {y['elapsed_sec']} |"
        )
    rows = [
        ("3개 통과한 건수(10건 중)", "full_pass_runs"), ("통과한 코스 수(합)", "passed_plans"),
        ("다시 고름(합)", "replans"), ("체류 범위 밖 곳", "stay_out_of_range"),
        ("맛집·카페 2곳+ 코스", "food_2plus_plans"), ("마지막 장소 세 코스 같음(건)", "same_last_all"),
        ("야경 일몰 전 도착", "night_before_sunset"), ("야경 장소 수", "night_stops"),
        ("세 코스 모두에 나온 장소(식당 제외)", "shared_all"), ("예비 사용", "spare_used"),
    ]
    out += ["", f"| 합계(전체 10조건) | {la} | {lb} |", "|---|---|---|"]
    out += [f"| {n} | {sa['all'][k]} | {sb['all'][k]} |" for n, k in rows]
    out.append(f"| 가장 오래 걸린 조건(초) | {sa['all']['max_elapsed']} | {sb['all']['max_elapsed']} |")
    out += ["", "실패 이유 (전 시도, 코스 수, 평균)", "",
            f"| 범위 | {la} | {lb} |", "|---|---|---|",
            f"| 전체 10조건 | {_fails(sa['all']['fail_counts'])} | {_fails(sb['all']['fail_counts'])} |",
            f"| {'·'.join(IMPOSSIBLE)} 뺌 | {_fails(sa['without']['fail_counts'])} | {_fails(sb['without']['fail_counts'])} |"]
    return "\n".join(out)


# ---------------------------------------------------------------- 실행


def check_llm() -> str | None:
    """실제 LLM을 쓸 수 없으면 이유 문장을, 쓸 수 있으면 None. 키 값은 말하지 않는다."""
    client = get_client()
    if isinstance(client, LLMError):
        return client.message
    if isinstance(client, FakeLLMClient):
        return "LLM_MODEL이 비었거나 fake라서 실제 LLM을 쓸 수 없다"
    tokens = max_output_tokens()
    if isinstance(tokens, LLMError):
        return tokens.message
    return None


def db_line() -> str:
    from app.db import database_url

    if database_url():
        return "DB: 실제 DB (DATABASE_URL 사용, 읽기만 한다)"
    return "DB: 가짜 장소 14곳 (DATABASE_URL이 없어 실제 DB가 아니다)"


def run_cases(
    cases: list[dict[str, Any]], version: str, plan_count: int | None = None
) -> list[dict[str, Any]]:
    from app.services.tools import build_tools

    rows = []
    client = get_client()
    for case in cases:
        request = case_request(case)
        started = time.monotonic()
        try:
            tools = build_tools(None, request, region=case["region"])
            ai_request, ai_tools = for_ai(request, tools)  # AI에는 실제 차 시각에 맞춘 조건을 준다 (서버와 같게)
            cands = {c.place_id: c for c in tools.list_candidates(request)}
            t0 = time.monotonic()
            run = run_generation(
                ai_request, ai_tools, client=client, prompt_version=version, plan_count=plan_count,
                concurrent_replan=True,  # 서버는 client 없이 불러 동시에 다시 고른다. 여기는 client를 넘겨도 같게
            )
            elapsed = time.monotonic() - t0
            # 다시 검증: 사용자가 고른 원래 시각으로 새로 만든 도구. 통과 수는 이 결과로 센다
            check_tools = build_tools(None, request, region=case["region"])
            rechecked = sum(1 for p in run.result.plans if check_tools.validate_plan(p).passed)
            row = make_row(case, request, run, cands, elapsed, rechecked)
        except Exception as e:  # 한 조건이 죽어도 나머지는 돈다. 주소·키가 섞일 수 있어 종류만 남긴다
            row = error_row(case, f"{type(e).__name__}", time.monotonic() - started)
        rows.append(row)
        want = plan_count or 3
        print(f"  {case['id']} {case['region']} → 통과 {row['passed_plans']}/{want}, {row['elapsed_sec']}초", flush=True)
    return rows


def save(rows: list[dict[str, Any]], version: str, text: str, plan_count: int | None = None) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M%S")
    tag = f"_pc{plan_count}" if plan_count else ""  # --plan-count를 준 실행은 파일 이름으로 가린다
    base = RESULTS_DIR / f"dev_run_{version}{tag}_{stamp}"
    base.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_suffix(".md").write_text(text, encoding="utf-8")
    return base.with_suffix(".md")


def main(argv: list[str] | None = None) -> int:
    load_dotenv(REPO_ROOT / ".env")
    for stream in (sys.stdout, sys.stderr):  # 윈도우 기본 글꼴(cp949)에서 '—' 같은 글자로 죽지 않게
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION, choices=sorted(PROMPT_SETS))
    ap.add_argument("--case", action="append", help="조건 id (여러 번 줄 수 있다). 없으면 전부")
    ap.add_argument("--plan-count", type=int, default=None, help="만들 코스 수 (1~3). 없으면 3")
    ap.add_argument("--compare", nargs=2, metavar=("A.json", "B.json"))
    ap.add_argument(
        "--compare-avg", nargs=2, metavar=("A1.json,A2.json", "B1.json,B2.json"),
        help="같은 프롬프트로 여러 번 돌린 json을 쉼표로 묶어 평균으로 비교",
    )
    args = ap.parse_args(argv)
    if args.plan_count is not None and not 1 <= args.plan_count <= 3:
        ap.error("--plan-count는 1~3이어야 한다")

    if args.compare_avg:
        groups = [[json.loads(Path(p).read_text(encoding="utf-8")) for p in g.split(",")] for g in args.compare_avg]
        labels = [g[0][0].get("prompt_version", "?") for g in groups]
        print(render_average_compare(groups[0], groups[1], labels[0], labels[1]))
        return 0
    if args.compare:
        a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
        print(render_compare(a, b, a[0].get("prompt_version", "A"), b[0].get("prompt_version", "B")))
        return 0

    print(db_line())
    problem = check_llm()
    if problem:
        print(f"멈춤: {problem}. .env의 LLM 설정을 확인해 주세요.")
        return 2
    cases = load_cases()
    if args.case:
        cases = [c for c in cases if c["id"] in set(args.case)]
        if not cases:
            print("그런 조건 id가 없다")
            return 1
    print(f"코스 수 {args.plan_count or 3}, 프롬프트 {args.prompt_version}, 모델 {os.getenv('LLM_MODEL')}, 조건 {len(cases)}개")
    rows = run_cases(cases, args.prompt_version, args.plan_count)
    text = render_table(rows, f"dev_run {args.prompt_version}") + "\n" + render_messages(rows)
    text += f"\n\n조건: {SERVER_LIKE}. 통과 수는 원래 시각의 새 도구로 다시 검증한 값."
    saved = save(rows, args.prompt_version, text, args.plan_count)  # 찍기 전에 먼저 저장한다 (실행이 길고 LLM 비용이 든다)
    print("\n" + text)
    print(f"\n저장: {saved.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
