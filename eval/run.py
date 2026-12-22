r"""홀드아웃 측정: eval/cases.json(20개)을 돌려 "실제로 갈 수 있는 코스 비율"을 eval/report.md에 쌓는다.

  .venv\Scripts\python eval/run.py --prompt-version v3                  # 가짜 LLM (기본). report.md에 "발표에 쓰지 않음"으로 남는다
  .venv\Scripts\python eval/run.py --prompt-version v3 --real --holdout # 실제 LLM. cases.json은 --holdout을 같이 붙여야 한다
  .venv\Scripts\python eval/run.py --cases eval/dev_cases.json --real   # 개발용 조건은 --holdout 없이 실제 LLM으로 돌릴 수 있다

- 기본값은 가짜 LLM이다. .env에 실제 키가 있어도 --real이 없으면 LLM을 부르지 않는다.
  cases.json을 --real로 돌리려면 --holdout도 같이 붙인다. 없으면 LLM을 부르기 전에 안내만 내고 끝낸다.
- 조건마다 도구를 build_tools(None, request, region=조건의 지역)로 새로 만든다 (DATABASE_URL이 있으면 실제 DB, 읽기만).
  주소·키는 찍지 않는다. 첫 줄에 어느 쪽 DB인지만 찍는다.
- 서버와 같은 조건: AI에는 서버 generate.py의 _for_ai로 맞춘 출발·귀가 시각을 준다(dev_run.for_ai). 실제 LLM이면 떨어진
  코스를 서버처럼 동시에 다시 고른다(concurrent_replan). 다시 검증과 예비 방식은 사용자가 고른 원래 시각을 쓴다.
- LLM 방식: app.agent.pipeline.run_generation(prompt_version=...). 다시 고른 횟수와 실패 이유는 .log.trace에서 읽는다.
  예비 방식(코드만): app.services.stub_planner.stub_generate_courses(request, tools). 가져다 쓰기만 한다.
- 결과 코스는 build_tools로 새로 만든 도구의 validate_plan으로 따로 다시 검증한다.
  지어낸 장소는 최종 코스의 place_id를 그 도구가 새로 준 후보 목록과 대조해 센다.
  LLM이 중간에 냈다가 걸러진 후보 밖 장소는 LLM 답을 감싸서(RecordingClient) 센다.
- 한 조건이 오류로 죽어도 나머지는 돈다. 그 조건은 "실행 오류"로 따로 세고 기대와 같은 결과로 세지 않는다. 오류는 종류만 남긴다.
- cases.json 결과를 보고 프롬프트나 생성 코드를 고치지 않는다 (홀드아웃). expect는 돌려 보기 전에 정한 값이다.
- eval/dev_run.py의 함수를 가져다 쓴다 (case_request, failure_counts, check_llm, db_line, for_ai).
"""

# ruff: noqa: E501
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import dev_run  # noqa: E402
from app.agent.llm import FakeLLMClient, LLMTransportError, get_client  # noqa: E402
from app.agent.pipeline import run_generation  # noqa: E402
from app.agent.prompt import DEFAULT_PROMPT_VERSION, PLAN_COUNT, PROMPT_SETS, intensity_info  # noqa: E402
from app.clock import KST  # noqa: E402
from app.config import load  # noqa: E402
from app.db import database_url  # noqa: E402
from app.services.stub_planner import stub_generate_courses  # noqa: E402
from app.services.tools import build_tools  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

REPO_ROOT = dev_run.REPO_ROOT
CASES_FILE = REPO_ROOT / "eval" / "cases.json"
REPORT_FILE = REPO_ROOT / "eval" / "report.md"
RESULTS_DIR = dev_run.RESULTS_DIR
COMPARE_FILE = RESULTS_DIR / "compare_v2_v3_avg.md"

EXPECTS = ("pass", "fail", "none")  # any는 자동으로 못 가린다 (dev_cases.json에만 있다)
EXPECT_KO = {"pass": "코스 3개 통과", "fail": "ok=False", "none": "통과 0개", "any": "가리지 않음"}
GOT_KO = {"pass": "3개 통과", "partial": "일부만 통과", "none": "통과 0개", "mismatch": "다시 검증 불일치", "error": "실행 오류"}
WEEKDAYS = "월화수목금토일"
NA = "해당 없음"
NOT_MEASURED = "아직 재지 않음"
FAKE_BANNER = "# ⚠️ 가짜 LLM 결과, 발표에 쓰지 않음 ⚠️"
START, END, RUNS = "<!-- README-TABLE:START -->", "<!-- README-TABLE:END -->", "<!-- RUNS -->"


# ---------------------------------------------------------------- 가짜 LLM (기본값)


class CaseFakeLLM(FakeLLMClient):
    """네트워크 없는 가짜. 그 조건의 후보로 코스를 만들어 답한다 (조합·다시 고르기만, 카드 글은 못 해 템플릿으로 간다).

    진짜 LLM이 아니므로 이 결과로 프롬프트를 평가하지 않는다. run.py가 끝까지 도는지 보는 용도다.
    """

    def __init__(self, candidates: list[Any], intensity: str) -> None:
        super().__init__()
        self.cands = candidates
        _, self.count = intensity_info(intensity)
        row = next(r for r in load("intensity.json")["intensities"] if r["code"] == intensity)
        self.stay = (row["stay_min_low"] + row["stay_min_high"]) // 2
        food = dev_run.food_category()
        self.foods = [c for c in candidates if food in c.categories]
        self.others = [c for c in candidates if food not in c.categories]
        self.turn = 0

    def _plan(self, k: int) -> dict[str, Any]:
        n = self.count - 1
        picks = [self.others[(self.turn * n + k * n + i) % len(self.others)] for i in range(n)] if self.others else []
        if self.foods:
            picks.insert(len(picks) // 2, self.foods[(self.turn + k) % len(self.foods)])
        return {
            "region": self.cands[0].region,
            "title": f"가짜 코스 {self.turn}-{k}",
            "focus": [],
            "stops": [{"place_id": c.place_id, "stay_min": self.stay} for c in picks],
        }

    def complete(self, system, user, *, json_schema, timeout_sec=0.0, max_output_tokens=None, image=None):  # noqa: ANN001
        title = json_schema.get("title")
        self.turn += 1
        if title == "PlannerOutput":
            return json.dumps({"plans": [self._plan(k) for k in range(PLAN_COUNT)]}, ensure_ascii=False)
        if title == "ReplanOutput":
            return json.dumps({"plan": self._plan(0), "changes": ["가짜 LLM이 장소를 바꿈"]}, ensure_ascii=False)
        raise LLMTransportError("가짜 LLM은 코스 조합만 답한다")


class RecordingClient:
    """LLM 답을 그대로 돌려주면서, 후보에 없는 place_id가 몇 번 나왔는지 센다 (장소 이름·키는 남기지 않는다)."""

    def __init__(self, inner: Any, known_ids: set[str]) -> None:
        self.inner = inner
        self.known = known_ids
        self.invented = 0
        self._lock = threading.Lock()  # 다시 고르기를 동시에 부르면 여러 스레드가 센다

    def complete(self, system, user, **kw):  # noqa: ANN001, ANN003
        text = self.inner.complete(system, user, **kw)
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return text
        plans = (
            data.get("plans")
            if isinstance(data, dict) and "plans" in data
            else [data.get("plan")]
            if isinstance(data, dict)
            else []
        )
        found = 0
        for plan in plans or []:
            for stop in (plan or {}).get("stops", []) if isinstance(plan, dict) else []:
                pid = stop.get("place_id") if isinstance(stop, dict) else None
                if pid is not None and pid not in self.known:
                    found += 1
        if found:
            with self._lock:
                self.invented += found
        return text


# ---------------------------------------------------------------- 판정 (순수 함수)


def judge(expect: str, ok: bool, rechecked: int, want: int = PLAN_COUNT) -> tuple[str, bool | None]:
    """(결과 이름, 기대와 같은가). ok는 파이프라인이 말한 값, rechecked는 새 검증으로 다시 통과한 코스 수.

    pass: ok이고 코스 3개가 모두 다시 통과 / fail: ok=False / none: ok=False이고 통과한 코스 0개.
    ok=True인데 다시 검증이 3개를 못 채우면 "다시 검증 불일치"다 (pass로도 세지 않는다).
    """
    if ok and rechecked == want:
        got = "pass"
    elif ok:
        got = "mismatch"
    elif rechecked == 0:
        got = "none"
    else:
        got = "partial"
    if expect == "pass":
        return got, got == "pass"
    if expect == "fail":
        return got, not ok
    if expect == "none":
        return got, got == "none"
    return got, None


def error_row(case: dict[str, Any], method: str, kind: str, elapsed: float) -> dict[str, Any]:
    return {
        "id": case["id"],
        "region": case["region"],
        "method": method,
        "status": "error",
        "error": kind,
        "expect": case["expect"],
        "got": "error",
        "match": False if case["expect"] in EXPECTS else None,
        "ok": False,
        "recheck_passed": 0,
        "invented_final": 0,
        "invented_mid": None,
        "rounds": 0,
        "replans": None,
        "llm_calls": None,
        "fail_counts": {},
        "reason": None,
        "elapsed_sec": round(elapsed, 1),
        "mismatch": False,
    }


def run_one(case: dict[str, Any], method: str, version: str, make_client, build=None, concurrent: bool = False) -> dict[str, Any]:  # noqa: ANN001
    """한 조건을 한 방식(llm / stub)으로 돌린다. 오류는 종류만 남긴 error_row로 돌려준다.

    concurrent: 실제 LLM일 때 True. 떨어진 코스를 서버처럼 동시에 다시 고른다 (가짜 LLM은 스레드에 안전하지 않아 차례로)."""
    started = time.monotonic()
    build = build or build_tools  # 테스트는 가짜 도구를 넣는다
    try:
        request = dev_run.case_request(case)
        gen_tools = build(None, request, region=case["region"])
        t0 = time.monotonic()
        client = None
        if method == "llm":
            ai_request, ai_tools = dev_run.for_ai(request, gen_tools)  # AI에는 실제 차 시각에 맞춘 조건 (서버와 같게)
            cands = ai_tools.list_candidates(ai_request)  # 후보는 사용자가 고른 시각 그대로와 같다
            client = RecordingClient(make_client(cands, case), {c.place_id for c in cands})
            run = run_generation(ai_request, ai_tools, client=client, prompt_version=version, concurrent_replan=concurrent)
            result, log = run.result, run.log
        else:
            result, log = stub_generate_courses(request, gen_tools), None  # 서버처럼 원래 시각 그대로
        elapsed = time.monotonic() - t0
        # 다시 검증: 사용자가 고른 원래 시각(request)으로 도구를 새로 만들어 validate_plan만 부른다. 통과 수는 이 값으로 센다. 후보 목록도 새로 받아 대조한다
        check_tools = build(None, request, region=case["region"])
        fresh = {c.place_id for c in check_tools.list_candidates(request)}
        rechecked = sum(1 for p in result.plans if check_tools.validate_plan(p).passed)
        got, match = judge(case["expect"], result.ok, rechecked)
        if method == "llm":
            fails, reason = dev_run.failure_counts(log.trace), log.reason
        else:  # 예비 방식은 시도 기록이 없다. 마지막 실패 몇 개의 규칙만 센다
            fails = dict(Counter(f.rule for v in result.failures for f in v.failures))
            reason = None
        return {
            "id": case["id"],
            "region": case["region"],
            "method": method,
            "status": "ok",
            "error": None,
            "expect": case["expect"],
            "got": got,
            "match": match,
            "ok": result.ok,
            "recheck_passed": rechecked,
            "mismatch": len(result.checks) != rechecked,
            "invented_final": sum(1 for p in result.plans for s in p.stops if s.place_id not in fresh),
            "invented_mid": client.invented if client else None,
            "rounds": result.attempts,
            "replans": sum(1 for t in log.trace if t["kind"] == "replan") if log else None,
            "llm_calls": log.llm_calls if log else None,
            "fail_counts": fails,
            "reason": reason,
            "elapsed_sec": round(elapsed, 1),
        }
    except Exception as e:  # 한 조건이 죽어도 나머지는 돈다. 주소·키가 섞일 수 있어 종류만 남긴다
        return error_row(case, method, type(e).__name__, time.monotonic() - started)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    done = [r for r in rows if r["status"] == "ok"]
    pass_rows = [r for r in rows if r["expect"] == "pass"]
    judged = [r for r in rows if r["expect"] in EXPECTS]
    llm = [r for r in done if r["replans"] is not None]
    fails: Counter[str] = Counter()
    fails_pass: Counter[str] = Counter()
    for r in done:
        fails.update(r["fail_counts"])
        if r["expect"] == "pass":
            fails_pass.update(r["fail_counts"])

    def avg(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 1) if xs else None

    return {
        "cases": n,
        "errors": n - len(done),
        "passed": sum(1 for r in done if r["got"] == "pass"),  # 3개 모두 다시 검증 통과한 조건
        "match": sum(1 for r in judged if r["match"] is True),
        "judged": len(judged),
        "made_three": sum(1 for r in done if r["ok"]),  # 파이프라인이 코스 3개를 다 냈다고 한 조건
        "made_three_pass_rows": sum(1 for r in pass_rows if r["status"] == "ok" and r["ok"]),
        "pass_rows": len(pass_rows),
        "courses_passed": sum(r["recheck_passed"] for r in done),
        "course_slots": n * PLAN_COUNT,
        "avg_replans": avg([r["replans"] for r in llm]),
        "avg_rounds": avg([r["rounds"] for r in llm]),
        "avg_elapsed": avg([r["elapsed_sec"] for r in done]),
        "invented_final": sum(r["invented_final"] for r in done),
        "invented_mid": sum(r["invented_mid"] for r in llm) if llm else None,
        "mismatch": sum(1 for r in done if r["mismatch"]),
        "fail_counts": dict(fails),
        "fail_counts_pass_rows": dict(fails_pass),
        "reasons": dict(Counter(r["reason"] for r in done if r["reason"])),
        "errors_by_kind": dict(Counter(r["error"] for r in rows if r["status"] == "error")),
        "is_llm": bool(llm),
    }


# ---------------------------------------------------------------- 표


def frac(n: int, d: int) -> str:
    return f"{n}/{d}" + (f" ({round(100 * n / d)}%)" if d else "")


def num(x: float | None) -> str:
    return "—" if x is None else f"{x}"


def fails_text(d: dict[str, int]) -> str:
    return ", ".join(f"{k}×{v}" for k, v in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))) or "-"


def compare_table(llm: dict[str, Any], stub: dict[str, Any] | None) -> str:
    """LLM 방식과 예비 방식 비교. 뜻이 다른 숫자(다시 고른 횟수 등)는 나란히 두지 않고 해당 없음으로 적는다."""
    s = stub
    rows = [
        (
            "통과 수/전체 (조건 단위, 코스 3개 모두 다시 검증 통과)",
            frac(llm["passed"], llm["cases"]),
            frac(s["passed"], s["cases"]) if s else NA,
        ),
        ("기대와 같은 결과 수/전체", frac(llm["match"], llm["judged"]), frac(s["match"], s["judged"]) if s else NA),
        (
            "코스 3개가 다 나온 비율 (전체 조건 기준)",
            frac(llm["made_three"], llm["cases"]),
            frac(s["made_three"], s["cases"]) if s else NA,
        ),
        (
            "코스 3개가 다 나온 비율 (기대 pass 조건만 기준)",
            frac(llm["made_three_pass_rows"], llm["pass_rows"]),
            frac(s["made_three_pass_rows"], s["pass_rows"]) if s else NA,
        ),
        (
            "다시 검증을 통과한 코스 수/전체 자리",
            frac(llm["courses_passed"], llm["course_slots"]),
            frac(s["courses_passed"], s["course_slots"]) if s else NA,
        ),
        ("평균 다시 고른 횟수", num(llm["avg_replans"]), NA + " (예비 방식은 조합을 여러 번 탐색하는 방식이라 뜻이 다르다)"),
        ("평균 라운드 수", num(llm["avg_rounds"]), NA + " (위와 같은 이유)"),
        ("평균 시간(초)", num(llm["avg_elapsed"]), num(s["avg_elapsed"]) if s else NA),
        ("실행 오류 조건 수", str(llm["errors"]), str(s["errors"]) if s else NA),
        ("지어낸 장소 수 (최종 코스, 새 후보 목록과 대조)", str(llm["invented_final"]), str(s["invented_final"]) if s else NA),
        ("후보 밖 장소 수 (LLM이 중간에 냈다가 걸러진 것, LLM 답에서 센 값)", num(llm["invented_mid"]), NA),
        ("다시 검증이 파이프라인 검증과 다른 조건 수", str(llm["mismatch"]), str(s["mismatch"]) if s else NA),
    ]
    out = ["| 항목 | LLM 방식 | 예비 방식(코드만) |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    return "\n".join(out)


def failure_table(llm: dict[str, Any], stub: dict[str, Any] | None) -> str:
    rules_seen = sorted(
        set(llm["fail_counts"]) | set(stub["fail_counts"] if stub else {}),
        key=lambda k: (-llm["fail_counts"].get(k, 0), k),
    )
    out = [
        "| 실패 이유(rule) | LLM 방식: 전 시도 코스 수 | LLM 방식: 기대 pass 조건만 | 예비 방식: 마지막 실패 몇 개 기준 |",
        "|---|---|---|---|",
    ]
    for k in rules_seen:
        out.append(
            f"| {k} | {llm['fail_counts'].get(k, 0)} | {llm['fail_counts_pass_rows'].get(k, 0)} | {(stub or {}).get('fail_counts', {}).get(k, 0)} |"
        )
    if not rules_seen:
        out.append("| (실패 없음) | 0 | 0 | 0 |")
    out += ["", f"LLM 방식이 코스 3개를 못 채우고 끝난 이유(끝 사유): {fails_text(llm['reasons'])}"]
    return "\n".join(out)


def case_table(cases: list[dict[str, Any]], llm_rows: list[dict[str, Any]], stub_rows: list[dict[str, Any]]) -> str:
    stub_by = {r["id"]: r for r in stub_rows}

    def mark(v: bool | None) -> str:
        return "—" if v is None else ("O" if v else "X")

    out = [
        "| 조건 | 지역 | 날짜(요일) | 시간 | 예산 | 강도 | 기대 | LLM 결과 | 통과 | 라운드/다시 고름 | 시간(초) | 일치 | 예비 결과 | 예비 일치 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c, r in zip(cases, llm_rows, strict=True):
        d = date.fromisoformat(c["trip_date"])
        s = stub_by.get(c["id"])
        err = f" ({r['error']})" if r["status"] == "error" else ""
        out.append(
            f"| {c['id']} | {c['region']} | {c['trip_date']}({WEEKDAYS[d.weekday()]}) | {c['depart']}~{c['return_by']} "
            f"| {c['budget_per_person']:,} | {c['intensity']} | {c['expect']} | {GOT_KO[r['got']]}{err} | {r['recheck_passed']}/{PLAN_COUNT} "
            f"| {r['rounds']}/{num(r['replans'])} | {r['elapsed_sec']} | {mark(r['match'])} "
            f"| {GOT_KO[s['got']] if s else NA} | {mark(s['match']) if s else NA} |"
        )
    return "\n".join(out)


def conditions_text(meta: dict[str, Any]) -> str:
    if not meta.get("server_conditions"):
        return "이 조건을 맞추기 전에 잰 값 (고른 시각을 그대로 AI에 줌, 차례로 다시 고름)"
    if meta.get("concurrent_replan"):
        return dev_run.SERVER_LIKE
    return "실제 차 시각만 서버와 같음 (가짜 LLM이라 차례로 다시 고름)"


def render_section(
    meta: dict[str, Any], cases: list[dict[str, Any]], llm_rows: list[dict[str, Any]], stub_rows: list[dict[str, Any]]
) -> str:
    llm_s = summarize(llm_rows)
    stub_s = summarize(stub_rows) if stub_rows else None
    fake = meta["llm"] == "fake"
    model = "가짜 (LLM을 부르지 않음)" if fake else f"실제 ({meta['model']})"
    db = "실제 DB (읽기만)" if meta["db"] == "real" else "가짜 장소 14곳 (실제 DB 아님)"
    out = [f"## 실행 {meta['stamp']} · 프롬프트 {meta['prompt_version']} · {meta['cases_name']}", ""]
    if fake:
        out += [FAKE_BANNER, ""]
    out += [
        "| 항목 | 값 |",
        "|---|---|",
        f"| 실행 시각 | {meta['stamp']} |",
        f"| 프롬프트 버전 | {meta['prompt_version']} |",
        f"| 모델 표시 | {model} |",
        f"| DB 표시 | {db} |",
        f"| 조건 파일 | {meta['cases_name']} ({len(cases)}개{'' if meta['complete'] else ', 일부만 돌림'}) |",
        f"| 잰 조건 | {conditions_text(meta)} |",
        "",
        compare_table(llm_s, stub_s),
        "",
        "### 실패 이유 분포",
        "",
        failure_table(llm_s, stub_s),
        "",
        "### 조건별 결과",
        "",
        case_table(cases, llm_rows, stub_rows),
    ]
    errs = [r for r in llm_rows + stub_rows if r["status"] == "error"]
    if errs:
        out += ["", "실행 오류 (종류만 남김): " + ", ".join(f"{r['id']}[{r['method']}] {r['error']}" for r in errs)]
    out += [
        "",
        "읽는 법: 통과=코스 3개가 모두 build_tools로 새로 만든 도구의 validate_plan을 다시 통과. "
        "기대 일치: pass=3개 통과, fail=ok=False, none=ok=False이고 통과 0개. 실행 오류는 일치로 세지 않는다.",
        "",
    ]
    return "\n".join(out)


# ---------------------------------------------------------------- README용 맨 위 표


def parse_compare(text: str) -> dict[str, Any]:
    """compare_v2_v3_avg.md의 표를 그대로 읽는다 (없는 숫자는 만들지 않는다)."""
    tables: dict[str, list[list[str]]] = {}
    current = None
    for line in text.splitlines():
        if not line.startswith("|"):
            current = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0].startswith(("합계", "범위")):
            current = cells[0].split("(")[0].strip()
            tables[current] = [cells]
        elif current and not set(line) <= set("|-: "):
            tables[current].append(cells)
    first = text.splitlines()[0] if text else ""
    return {"first": first, "totals": tables.get("합계", []), "fails": tables.get("범위", [])}


def md_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


def qualifying_runs(results_dir: Path = RESULTS_DIR) -> dict[str, dict[str, Any]]:
    """cases.json 전체를 실제 LLM·실제 DB로 돌린 결과 중 프롬프트 버전별 가장 늦은 것."""
    best: dict[str, dict[str, Any]] = {}
    for p in sorted(results_dir.glob("run_cases_*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            m = data["meta"]
        except (OSError, ValueError, KeyError):
            continue
        if (
            m.get("cases_name") == CASES_FILE.name
            and m.get("llm") == "real"
            and m.get("db") == "real"
            and m.get("complete")
            and m.get("server_conditions")  # 서버와 같은 조건으로 잰 실행만 (맞추기 전 값은 채우지 않는다)
            and m.get("cases_run") == m.get("cases_total") == len(data["rows"]["llm"])
            and all(r["status"] == "ok" for r in data["rows"]["llm"])  # 실행 오류가 섞인 실행은 채우지 않는다
        ):
            if m["prompt_version"] not in best or m["stamp"] >= best[m["prompt_version"]]["meta"]["stamp"]:
                best[m["prompt_version"]] = data
    return best


def render_header(results_dir: Path = RESULTS_DIR, compare_file: Path = COMPARE_FILE) -> str:
    runs = qualifying_runs(results_dir)
    out = [
        "## README에 옮길 표",
        "",
        "cases.json(홀드아웃 20개)을 실제 LLM과 실제 DB로 돌린 결과로만 채운다. 가짜 LLM·가짜 DB로 돌린 결과는 여기에 넣지 않는다.",
        "",
        "| 방식 | 검증 통과율 | 기대와 같은 결과 | 평균 다시 고른 횟수 | 평균 시간(초) | 잰 때 |",
        "|---|---|---|---|---|---|",
    ]
    if not runs:
        out += [
            f"| LLM 방식 | {NOT_MEASURED} | {NOT_MEASURED} | {NOT_MEASURED} | {NOT_MEASURED} | - |",
            f"| 예비 방식(코드만) | {NOT_MEASURED} | {NOT_MEASURED} | {NA} | {NOT_MEASURED} | - |",
        ]
    else:
        latest = None
        for v, data in sorted(runs.items()):
            s = summarize(data["rows"]["llm"])
            out.append(
                f"| LLM 방식 ({v}) | {frac(s['passed'], s['cases'])} | {frac(s['match'], s['judged'])} | {num(s['avg_replans'])} "
                f"| {num(s['avg_elapsed'])} | {data['meta']['stamp']} |"
            )
            if latest is None or data["meta"]["stamp"] >= latest["meta"]["stamp"]:
                latest = data
        if latest and latest["rows"].get("stub"):
            s = summarize(latest["rows"]["stub"])
            out.append(
                f"| 예비 방식(코드만) | {frac(s['passed'], s['cases'])} | {frac(s['match'], s['judged'])} | {NA} "
                f"| {num(s['avg_elapsed'])} | {latest['meta']['stamp']} |"
            )
        else:
            out.append(f"| 예비 방식(코드만) | {NOT_MEASURED} | {NOT_MEASURED} | {NA} | {NOT_MEASURED} | - |")
    out += [
        "",
        '검증 통과율 = 코스 3개가 모두 다시 검증을 통과한 조건 수/전체. 예비 방식의 "다시 고른 횟수"는 뜻이 달라 해당 없음으로 둔다 '
        "(코드가 조합을 여러 번 탐색하는 방식이라 LLM이 다시 고르는 횟수와 같지 않다).",
        "",
        "### 프롬프트 버전 비교 (A7 dev_run, dev_cases 10개로 잰 것)",
        "",
    ]
    text = compare_file.read_text(encoding="utf-8") if compare_file.exists() else ""
    if text:
        c = parse_compare(text)
        out += [
            "이 숫자는 이 조건을 맞추기 전에 잰 값이다 (AI에 고른 시각을 그대로 줬고, 떨어진 코스를 차례로 다시 골랐다. "
            f"{dev_run.SERVER_LIKE}이 아니다). "
            "홀드아웃이 아니라 프롬프트를 고칠 때 쓴 dev_cases.json 10개로 잰 것이다. 현재 프롬프트는 v2·v3라 v1이 아니라 v2·v3를 비교한다. "
            f"원본: eval/results/{compare_file.name} ({c['first']})",
            "",
            md_table(c["totals"]),
            "",
            "실패 이유 (전 시도, 코스 수, 평균)",
            "",
            md_table(c["fails"]),
        ]
    else:
        out.append(f"{compare_file.name}이 없어 옮기지 못했다.")
    return "\n".join(out) + "\n"


def update_report(
    section: str, report_file: Path = REPORT_FILE, results_dir: Path = RESULTS_DIR, compare_file: Path = COMPARE_FILE
) -> None:
    """맨 위 표는 매번 다시 만들고, 실행 기록은 아래로 쌓는다."""
    old = report_file.read_text(encoding="utf-8") if report_file.exists() else ""
    runs_text = old.split(RUNS, 1)[1].strip("\n") if RUNS in old else ""
    head = "# 평가 보고서 (eval/report.md)\n\n"
    body = f"{head}{START}\n{render_header(results_dir, compare_file)}{END}\n\n---\n\n{RUNS}\n"
    if runs_text:
        body += runs_text + "\n\n"
    body += section.rstrip("\n") + "\n"
    report_file.write_text(body, encoding="utf-8")


# ---------------------------------------------------------------- 실행


def gate(args: argparse.Namespace) -> str | None:
    """LLM을 부르기 전에 막을 이유가 있으면 안내 문장을 돌려준다."""
    holdout = Path(args.cases).resolve() == CASES_FILE.resolve()
    if args.real and holdout and not args.holdout:
        return (
            "멈춤: eval/cases.json은 홀드아웃이라 프롬프트를 다 고친 뒤 한 번만 실제 LLM으로 돌린다. "
            "정말 지금 돌리려면 --real과 함께 --holdout도 붙인다. 개발용 조건은 --cases eval/dev_cases.json --real로 돌린다. "
            "LLM은 부르지 않았다."
        )
    return None


def db_gate(args: argparse.Namespace) -> str | None:
    """cases.json을 실제 LLM으로 돌리는데 실제 DB가 아니면(DATABASE_URL 없음) LLM을 부르기 전에 막는다."""
    holdout = Path(args.cases).resolve() == CASES_FILE.resolve()
    if args.real and holdout and not database_url():
        return (
            "멈춤: DATABASE_URL이 없어 가짜 장소 14곳으로 돌게 된다. 홀드아웃은 실제 DB로만 잰다. "
            ".env에 DATABASE_URL을 넣고 다시 실행한다. LLM은 부르지 않았다."
        )
    return None


def _rel(p: Path) -> Path:
    """저장소 안이면 상대 경로로 (테스트처럼 밖이면 그대로)."""
    return p.relative_to(REPO_ROOT) if p.is_relative_to(REPO_ROOT) else p


def load_cases(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def main(argv: list[str] | None = None) -> int:
    load_dotenv(REPO_ROOT / ".env")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION, choices=sorted(PROMPT_SETS))
    ap.add_argument("--cases", default=str(CASES_FILE), help="조건 파일 (기본 eval/cases.json)")
    ap.add_argument("--case", action="append", help="조건 id (여러 번 줄 수 있다). 없으면 전부")
    ap.add_argument("--real", action="store_true", help="실제 LLM을 쓴다. 없으면 가짜 LLM")
    ap.add_argument("--holdout", action="store_true", help="cases.json(홀드아웃)을 실제 LLM으로 돌리는 걸 확인")
    ap.add_argument("--no-stub", action="store_true", help="예비 방식(코드만) 비교를 건너뛴다")
    args = ap.parse_args(argv)

    blocked = gate(args)
    if blocked:
        print(blocked)
        return 2

    blocked = db_gate(args)
    if blocked:
        print(blocked)
        return 2

    if args.real:
        problem = dev_run.check_llm()
        if problem:
            print(f"멈춤: {problem}. .env의 LLM 설정을 확인해 주세요.")
            return 2
        real_client = get_client()

        def make_client(cands, case):  # noqa: ANN001, ANN202
            return real_client
    else:
        os.environ["LLM_API_KEY"] = ""  # .env에 실제 키가 있어도 어떤 경로로도 실제 LLM이 불리지 않게 한다

        def make_client(cands, case):  # noqa: ANN001, ANN202
            return CaseFakeLLM(cands, case["intensity"])

    cases_path = Path(args.cases).resolve()
    cases = load_cases(cases_path)
    complete = not args.case
    if args.case:
        cases = [c for c in cases if c["id"] in set(args.case)]
        if not cases:
            print("그런 조건 id가 없다")
            return 1

    db_line = dev_run.db_line()
    print(db_line)
    real_db = bool(database_url())
    print(
        f"LLM: {'실제' if args.real else '가짜 (LLM을 부르지 않음)'}, 프롬프트 {args.prompt_version}, 조건 {cases_path.name} {len(cases)}개"
    )

    llm_rows: list[dict[str, Any]] = []
    stub_rows: list[dict[str, Any]] = []
    for c in cases:
        r = run_one(c, "llm", args.prompt_version, make_client, concurrent=args.real)
        llm_rows.append(r)
        line = f"  {c['id']} {c['region']} → LLM {GOT_KO[r['got']]} (기대 {c['expect']}), {r['elapsed_sec']}초"
        if not args.no_stub:
            s = run_one(c, "stub", args.prompt_version, make_client)
            stub_rows.append(s)
            line += f" / 예비 {GOT_KO[s['got']]}"
        print(line, flush=True)

    now = datetime.now(KST)
    meta = {
        "stamp": now.strftime("%Y-%m-%d %H:%M:%S KST"),
        "prompt_version": args.prompt_version,
        "llm": "real" if args.real else "fake",
        "model": os.getenv("LLM_MODEL") if args.real else None,
        "db": "real" if real_db else "fake",
        "cases_name": cases_path.name,
        "complete": complete,
        "cases_run": len(cases),
        "cases_total": len(load_cases(cases_path)),
        "server_conditions": True,  # 실제 차 시각으로 AI를 부름 (이 값이 없는 실행은 맞추기 전에 잰 것)
        "concurrent_replan": bool(args.real),
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    stem = re.sub(r"\.json$", "", cases_path.name)
    saved = RESULTS_DIR / f"run_{stem}_{args.prompt_version}_{meta['llm']}_{now.strftime('%Y%m%d-%H%M%S')}.json"
    saved.write_text(
        json.dumps({"meta": meta, "rows": {"llm": llm_rows, "stub": stub_rows}}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    update_report(render_section(meta, cases, llm_rows, stub_rows), REPORT_FILE, RESULTS_DIR, COMPARE_FILE)
    print(f"\n저장: {_rel(saved)}\n보고서: {_rel(REPORT_FILE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
