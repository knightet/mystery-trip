r"""places_sample.json로 코스 고르기를 한 번 돌려 본다.

  .venv\Scripts\python eval/try_planner.py [--region 공주] [--intensity NORMAL] [--show-prompt]

- LLM_MODEL이 비었거나 fake면 가짜 LLM(후보를 돌려 가며 고른 답)으로 돈다. 네트워크·키 없음.
- LLM_MODEL을 채우면 OpenAI(안건 1, 12/22 결정)로 실제 호출한다. LLM_API_KEY, LLM_MAX_OUTPUT_TOKENS도 .env에 있어야 한다.
- 코스 고르기에 걸린 시간(초)도 출력한다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

from agent_io import GenerateRequest  # noqa: E402
from app.agent.llm import FakeLLMClient, LLMError, get_client  # noqa: E402
from app.agent.planner import compose_plans  # noqa: E402
from app.agent.prompt import intensity_info, render_prompts  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from tests.agent.sample import load_sample  # noqa: E402

SAMPLE = REPO_ROOT / "apps" / "api" / "tests" / "agent" / "fixtures" / "places_sample.json"
FAKE_PLAN_COUNT = 3  # 가짜 LLM이 만들 코스 수 (실제 plan_count는 프롬프트 자리로 남아 있다)


def fake_answer(candidates, region: str, place_count: int) -> str:
    plans = []
    for k in range(FAKE_PLAN_COUNT):
        picks = [candidates[(k + i) % len(candidates)] for i in range(place_count)]
        plans.append(
            {
                "region": region,
                "title": f"가짜 코스 {k + 1}",
                "focus": [picks[0].categories[0]],
                "stops": [{"place_id": c.place_id, "stay_min": c.stay_min} for c in picks],
            }
        )
    return json.dumps({"plans": plans}, ensure_ascii=False)


def main() -> int:
    load_dotenv(REPO_ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default=os.getenv("DEMO_REGION") or "대전")
    ap.add_argument("--intensity", default="NORMAL", choices=["HARD", "NORMAL", "RELAXED"])
    ap.add_argument("--male", type=int, default=1)
    ap.add_argument("--female", type=int, default=1)
    ap.add_argument("--budget", type=int, default=30000)
    ap.add_argument("--depart", default="09:00")
    ap.add_argument("--return-by", default="21:00")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--show-prompt", action="store_true")
    args = ap.parse_args()

    sample = load_sample(SAMPLE)
    candidates = [c for c in sample.candidates if c.region == args.region]
    if not candidates:
        print(f"'{args.region}' 후보가 없다")
        return 1
    d = sample.trip_date.isoformat()
    request = GenerateRequest(
        male_count=args.male,
        female_count=args.female,
        budget_per_person=args.budget,
        trip_date=sample.trip_date,
        depart_after=datetime.fromisoformat(f"{d}T{args.depart}:00+09:00"),
        return_by=datetime.fromisoformat(f"{d}T{args.return_by}:00+09:00"),
        intensity=args.intensity,
        reveal_mode="FULL",
        seed=args.seed,
    )

    client = get_client()
    if isinstance(client, LLMError):
        print(f"실행 못 함: {client.message}")
        return 2
    if isinstance(client, FakeLLMClient):
        _, place_count = intensity_info(args.intensity)
        client.responder = lambda _s, _u: fake_answer(candidates, args.region, place_count)
        print("[가짜 LLM] 네트워크 없이 실행")
    print(f"후보 {len(candidates)}곳 ({args.region}), 샘플 전체에서 계약에 안 맞아 뺀 곳 {len(sample.skipped)}곳")
    for line in sample.skipped:
        print(f"  뺌 - {line}")

    if args.show_prompt:
        p = render_prompts(request, candidates, args.region)
        print("----- SYSTEM -----\n" + p.system + "\n----- USER -----\n" + p.user + "\n------------------")

    started = time.monotonic()
    res = compose_plans(request, candidates, client=client)
    elapsed = time.monotonic() - started
    if res.unresolved:
        print("채우지 못한 프롬프트 자리:", ", ".join(res.unresolved))
    if not res.ok:
        print(f"실패 (시도 {res.attempts}회, {elapsed:.1f}초): {res.error}")
        return 1
    names = {c.place_id: c.name for c in candidates}
    print(f"성공 (시도 {res.attempts}회, {elapsed:.1f}초)")
    for plan, focus in zip(res.plans, res.focus, strict=True):
        print(f"- {plan.title} / 중심 {focus}")
        for s in plan.stops:
            print(f"    {names[s.place_id]} ({s.stay_min}분)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
