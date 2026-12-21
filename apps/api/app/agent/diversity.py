"""코스 3개를 서로 다르게, 같은 seed면 같게 (A3).

- seed로 후보 순서를 섞는다. 같은 후보 집합 + 같은 seed → 같은 순서 (들어온 순서와 무관).
- seed가 없으면 새 seed를 하나 정해 결과(GenerationLog.seed)에 남긴다. 그 seed로 다시 돌리면 같은 순서다.
- 코스마다 다른 '분위기'(중심 카테고리 묶음)를 정해 프롬프트에 준다. 묶음은 config/categories.json의
  켜진 카테고리를 순서대로 둘씩 자른 것이다 (이름을 코드에 쓰지 않는다).
- few-shot 예시는 지역마다 1개, 지금 후보에 있는 장소로만 이뤄진 것만 쓴다.
"""

from __future__ import annotations

import json
import random
import secrets
from dataclasses import dataclass
from pathlib import Path

from agent_io import Candidate, PlanDraft

from app.config import load
from app.paths import REPO_ROOT
from app.repo.examples import ExampleCourse

SEED_EXAMPLES_FILE = REPO_ROOT / "db" / "seed" / "example_courses.json"
GROUP_SIZE = 2  # 분위기 묶음 하나에 든 카테고리 수 (프롬프트 '중심 카테고리 1~2개'와 같다)
BALANCED = "카테고리를 고르게 섞는다 (특정 카테고리에 치우치지 않는다)"


def resolve_seed(seed: int | None) -> int:
    """요청 seed가 있으면 그대로, 없으면 새로 정한다 (결과에 남겨 다시 재현할 수 있게)."""
    return seed if seed is not None else secrets.randbelow(2**31)


def shuffle_candidates(candidates: list[Candidate], seed: int) -> list[Candidate]:
    """place_id 순으로 정렬한 뒤 seed로 섞는다. 들어온 순서가 달라도 같은 seed면 같은 결과."""
    ordered = sorted(candidates, key=lambda c: c.place_id)
    random.Random(seed).shuffle(ordered)
    return ordered


# ---------- 코스 분위기 ----------


@dataclass(frozen=True)
class Theme:
    label: str  # 프롬프트에 쓰는 한 줄
    categories: tuple[str, ...] = ()  # 비면 '고르게 섞기'


def category_groups() -> list[tuple[str, ...]]:
    names = [c["name_ko"] for c in load("categories.json")["categories"] if c["enabled"]]
    return [tuple(names[i : i + GROUP_SIZE]) for i in range(0, len(names), GROUP_SIZE)]


def plan_themes(candidates: list[Candidate], seed: int, count: int, place_count: int) -> list[Theme]:
    """코스 count개의 분위기. 후보가 충분한 카테고리 묶음 중 seed로 고른 것 + 나머지는 고르게 섞기.

    묶음에 든 첫 번째 카테고리를 가진 후보가 코스 장소 수의 절반(올림) 이상이어야 그 묶음을 쓸 수 있다.
    seed가 다르면 어떤 묶음이 뽑히는지, 카드 순서가 어떻게 되는지가 달라진다.
    """
    need = -(-place_count // GROUP_SIZE)
    first = [c.categories[0] for c in candidates]
    usable = [g for g in category_groups() if sum(1 for f in first if f in g) >= need]
    rng = random.Random(seed)
    picked = rng.sample(usable, min(count - 1, len(usable)))
    themes = [Theme(label="·".join(g) + " 중심", categories=g) for g in picked]
    themes += [Theme(label=BALANCED)] * (count - len(themes))
    rng.shuffle(themes)
    return themes


def match_theme(
    plan: PlanDraft, candidates: list[Candidate], themes: list[Theme], open_idx: set[int]
) -> int:
    """코스의 실제 카테고리 구성(장소마다 첫 카테고리)으로 아직 비어 있는 분위기 중 가장 맞는 번호를 고른다.

    LLM이 코스를 어떤 순서로 내든, focus에 뭘 적든 상관없다. 점수가 같으면 번호가 작은 쪽.
    - 카테고리 묶음 분위기: 코스 장소 중 그 묶음에 든 장소 수
    - '고르게 섞기': 코스 장소 수 - 어느 한 묶음에 가장 많이 몰린 장소 수 + 1
    """
    first = {c.place_id: c.categories[0] for c in candidates}
    cats = [first[s.place_id] for s in plan.stops if s.place_id in first]
    in_group = [sum(1 for c in cats if c in g) for g in category_groups()]
    balanced = len(cats) - max(in_group, default=0) + 1  # +1: (2,1,1)처럼 고르게 퍼진 코스가 동점에서 이기게

    def score(i: int) -> int:
        cs = themes[i].categories
        return sum(1 for c in cats if c in cs) if cs else balanced

    return max(sorted(open_idx), key=score)


def render_themes(themes: list[Theme]) -> str:
    return "\n".join(f"- {i}번 코스: {t.label}" for i, t in enumerate(themes, start=1))


# ---------- few-shot ----------


def load_seed_examples(
    candidates: list[Candidate], path: Path = SEED_EXAMPLES_FILE
) -> list[ExampleCourse]:
    """db/seed/example_courses.json(이름 기준)을 지금 후보의 place_id로 바꾼다.
    이름이 후보에 없는 코스는 뺀다."""
    if not path.exists():
        return []
    by_name = {(c.region, c.name): c.place_id for c in candidates}
    out: list[ExampleCourse] = []
    for row in json.loads(path.read_text(encoding="utf-8"))["courses"]:
        ids = [by_name.get((row["region"], s["name"])) for s in row["stops"]]
        if any(i is None for i in ids):
            continue
        stops = tuple(
            {"seq": n, "place_id": pid, "stay_min": s["stay_min"]}
            for n, (pid, s) in enumerate(zip(ids, row["stops"], strict=True), start=1)
        )
        out.append(ExampleCourse(code=row["code"], title=row["title"], region=row["region"], stops=stops))
    return out


def pick_example(
    examples: list[ExampleCourse],
    candidates: list[Candidate],
    seed: int,
    exclude_codes: frozenset[str] = frozenset(),
) -> ExampleCourse | None:
    """현재 후보에 모든 장소가 있고 홀드아웃이 아닌 예시 중 지역당 1개 (seed로 고른다)."""
    region = candidates[0].region if candidates else None
    known = {c.place_id for c in candidates}
    ok = sorted(
        (
            e
            for e in examples
            if e.region == region
            and e.code not in exclude_codes
            and all(s["place_id"] in known for s in e.stops)
        ),
        key=lambda e: e.code,
    )
    return random.Random(seed).choice(ok) if ok else None


def render_example(example: ExampleCourse | None, candidates: list[Candidate]) -> str | None:
    """예시 한 개를 프롬프트 글로. 제목은 장소 이름이 들어 있을 수 있어 보여 주지 않는다."""
    if example is None:
        return None
    names = {c.place_id: c.name for c in candidates}
    stops = [{"place_id": s["place_id"], "stay_min": s["stay_min"]} for s in example.stops]
    order = " → ".join(names[s["place_id"]] for s in example.stops)
    body = json.dumps({"region": example.region, "stops": stops}, ensure_ascii=False, separators=(",", ":"))
    return f"방문 순서: {order}\n{body}"
