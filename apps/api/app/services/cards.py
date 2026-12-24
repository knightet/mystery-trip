"""코스 카드 직렬화 — 공개 방식별 숨김은 여기 serialize_card 한 곳에서만 한다 (reveal-rules 스킬).

- FULL: places(이름·카테고리·순서)   PARTIAL: category_sequence만   RANDOM: 둘 다 키 없음
- 세 방식 모두: 지역, 비용(교통 + 이용료, 식비 없음), 걸리는 시간, 출발 터미널·탈 버스, 귀가 시각
- PARTIAL·RANDOM 제목에 장소 이름이 들어 있으면 중립 제목으로 바꾼다
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from urllib.parse import quote

from agent_io import PlanDraft, RevealMode, ValidationResult

from app import config
from app.clock import KST
from app.repo.place_names import english_parts, shown_name
from app.repo.places import Place, TransitRoute
from app.services.stub_planner import TITLE_ENDINGS
from app.timetable import fare_at
from app.validator.engine import terminal_key

HANGUL = re.compile("[가-힣]")
TITLE_ENDINGS_EN = ("Day", "Tour", "Outing")  # TITLE_ENDINGS와 같은 차례


def _iso(dt) -> str:
    return dt.astimezone(KST).isoformat()


def name_parts(name: str) -> set[str]:
    """제목에 새면 안 되는 이름 조각: 전체, 괄호 앞, 첫 낱말(3자 이상). 예) '성심당 본점' → 성심당."""
    parts = {name.strip()}
    head = name.split("(")[0].strip()
    parts.add(head)
    first = head.split()[0] if head.split() else ""
    if len(first) >= 3:
        parts.add(first)
    return {p for p in parts if p}


def _english(file: str, key: str, name: str) -> str:
    return next((x["name_en"] for x in config.load(file)[key] if x["name_ko"] == name), name)


def _rule_title_en(title: str, region: str) -> str | None:
    """규칙 조합기 제목("함안 자연·풍경 산책")의 영어. 그 모양이 아니면 None."""
    for ko, en in zip(TITLE_ENDINGS, TITLE_ENDINGS_EN, strict=True):
        if title.startswith(f"{region} ") and title.endswith(f" {ko}"):
            kind = _english("categories.json", "categories", title[len(region) + 1:-len(ko) - 1])
            if not HANGUL.search(kind):
                return f"{_english('regions.json', 'regions', region)} {kind} {en}"
    return None


def _neutral_title(region: str, index: int, lang: str) -> str:
    if lang == "en":
        return f"{_english('regions.json', 'regions', region)} Mystery Course {index + 1}"
    return f"{region} 미스터리 코스 {index + 1}"


def safe_title(title: str, region: str, index: int, names: list[str], mode: RevealMode,
               lang: str = "ko", names_en: Iterable[str | None] = ()) -> str:
    if lang == "en" and HANGUL.search(title):  # 예시 코스·규칙 코드가 짠 코스의 제목은 한국어다
        return _rule_title_en(title, region) or _neutral_title(region, index, lang)
    if mode == "FULL":
        return title
    leaks = any(part in title for n in names for part in name_parts(n))
    if leaks or any(part in title.casefold() for n in names_en for part in english_parts(n)):
        return _neutral_title(region, index, lang)
    return title


def booking_sites(ride: dict, party: int = 1, cfg: dict | None = None) -> list[dict]:
    """이 차표를 인터넷으로 살 수 있는 공식 예매처 (config/booking.json). 확인 못 한 구간은 빈 목록.

    search_url이 있는 곳은 역·날짜·시각·인원이 채워진 화면으로 바로 연다 (prefilled)."""
    cfg = cfg if cfg is not None else config.load("booking.json")
    a, b, out = ride["from_terminal"], ride["to_terminal"], []
    for s in cfg["sites"]:
        names, pairs = s["stations"], s.get("pairs")
        if s["mode"] != ride["mode"] or a not in names or b not in names or (pairs and [a, b] not in pairs):
            continue
        url, search = s["url"], s.get("search_url")
        if search:
            at = datetime.fromisoformat(ride["depart_at"]).astimezone(KST)
            url = search.format_map({"from": quote(names[a]), "to": quote(names[b]), "date": f"{at:%Y%m%d}",
                                     "hour": f"{at:%H}0000", "party": party})
        out.append({"site_name": s["site_name"], "url": url, "from_station": names[a], "to_station": names[b],
                    "prefilled": bool(search)})
    return out


def needs_booking(mode: str | None, cfg: dict | None = None) -> bool:
    """기획서 8장: KTX·고속·시외버스면 '사전 예매 권장'."""
    cfg = cfg if cfg is not None else config.load("booking.json")
    return mode in cfg["booking_modes"]


def _with_booking(bus: dict | None, party: int, cfg: dict) -> dict | None:
    """카드의 첫 차에 공식 예매처를 붙인다 (계약 #79 OutboundBus.booking_sites)."""
    if bus is None:
        return None
    return {**bus, "booking_sites": booking_sites(bus, party, cfg)}


def outbound_bus(check: ValidationResult, outbound: TransitRoute | None) -> dict | None:
    """계약 OutboundBus (대전 → 지역 첫 차). 카드 outbound_bus·여행 outbound_bus가 함께 쓴다."""
    if outbound is None:
        return None
    a, b = terminal_key(outbound.from_terminal), terminal_key(outbound.to_terminal)
    leg = next((t for t in check.timeline if t.kind == "MOVE" and t.from_id == a and t.to_id == b), None)
    if leg is None:
        return None
    return {"mode": leg.mode or outbound.mode, "from_terminal": outbound.from_terminal,
            "to_terminal": outbound.to_terminal, "depart_at": _iso(leg.start_at),
            "arrive_at": _iso(leg.end_at), "fare": fare_at(outbound, leg.start_at) or 0}


def return_leg(check: ValidationResult, inbound: TransitRoute | None):
    """귀가 교통 구간 (지역 터미널 → 대전). 카드 return_time·여행 return_bus가 함께 쓴다."""
    if inbound is None:
        return None
    moves = [t for t in check.timeline if t.kind == "MOVE"]
    return next((t for t in reversed(moves) if t.from_id == terminal_key(inbound.from_terminal)
                 and t.to_id == terminal_key(inbound.to_terminal)), None)


def planned_leave_at(check: ValidationResult, inbound: TransitRoute | None) -> datetime | None:
    """계획한 돌아오는 차를 타려면 마지막 장소를 떠나야 하는 시각.

    leave_last_place_by는 귀가 시각 안에 닿는 '마지막' 차 기준이라, 더 이른 차를 계획했으면 이보다 늦다."""
    leg = return_leg(check, inbound)
    last = next((t for t in reversed(check.timeline) if t.kind == "STAY"), None)
    if leg is None or last is None:
        return None
    way = next((t for t in check.timeline if t.kind == "MOVE" and t.from_id == last.place_id
                and t.to_id == leg.from_id), None)
    walk = way.end_at - way.start_at if way is not None else timedelta(0)
    board = timedelta(minutes=config.rules()["transfer_buffer_min"])
    return max(last.end_at, leg.start_at - board - walk)


def return_bus(check: ValidationResult, inbound: TransitRoute | None) -> dict | None:
    """계약 ReturnBus. 대전 시내·귀가 교통 정보 없음·귀가 구간 없음이면 None."""
    leg = return_leg(check, inbound)
    if leg is None:
        return None
    return {"mode": leg.mode or inbound.mode, "from_terminal": inbound.from_terminal,
            "to_terminal": inbound.to_terminal, "planned_depart_at": _iso(leg.start_at),
            "fare": fare_at(inbound, leg.start_at)}


def ride_list(check: ValidationResult, routes: list[TransitRoute], party: int = 1) -> list[dict]:
    """계약 Ride 목록: 타는 순서대로 (갈아타면 두 번). 카드·여행의 outbound_rides·return_rides가 함께 쓴다.
    booking_sites는 미리 살 만한 차(기차·시외버스)에만 있다."""
    out, cfg = [], config.load("booking.json")
    for r in routes:
        a, b = terminal_key(r.from_terminal), terminal_key(r.to_terminal)
        leg = next((t for t in check.timeline if t.kind == "MOVE" and t.from_id == a and t.to_id == b), None)
        if leg is not None:
            ride = {"mode": leg.mode or r.mode, "from_terminal": r.from_terminal,
                    "to_terminal": r.to_terminal, "depart_at": _iso(leg.start_at),
                    "arrive_at": _iso(leg.end_at), "fare": fare_at(r, leg.start_at)}
            if needs_booking(ride["mode"], cfg):
                ride["booking_sites"] = booking_sites(ride, party, cfg)
            out.append(ride)
    return out


def serialize_card(
    index: int,
    plan: PlanDraft,
    check: ValidationResult,
    mode: RevealMode,
    places: dict[str, Place],
    outbound: TransitRoute | None = None,
    inbound: TransitRoute | None = None,
    lang: str = "ko",
    first: TransitRoute | None = None,
    last: TransitRoute | None = None,
    risk_flags: Sequence[str] = (),
    party: int = 1,
) -> dict:
    """계약 CourseCard (openapi). check는 이 plan의 통과한 ValidationResult.
    first·last는 대전에서 갈아탈 때만 있다 (validator/rides.py). 카드의 첫 차는 맨 먼저 타는 차다.
    party는 예매 화면에 채울 인원이다.
    영어(lang=en)면 장소 이름은 '영어 · 한국어'다 (shown_name)."""
    stops = [(i, s, places[s.place_id]) for i, s in enumerate(plan.stops, start=1)]
    names = [p.name for _, _, p in stops]
    card: dict = {"index": index, "title": safe_title(plan.title, plan.region, index, names, mode, lang,
                                                  [p.name_en for _, _, p in stops]),
                  "region": plan.region}
    if mode == "FULL":
        card["places"] = [
            {"seq": i, "place_id": s.place_id, "name": shown_name(p.name, p.name_en, lang),
             "category": p.categories[0],
             "stay_min": s.stay_min}
            for i, s, p in stops
        ]
    elif mode == "PARTIAL":
        card["category_sequence"] = [p.categories[0] for _, _, p in stops]

    booking = config.load("booking.json")
    tl = check.timeline
    moves = [t for t in tl if t.kind == "MOVE"]
    ret_leg = return_leg(check, inbound)
    going = [r for r in (first, outbound) if r is not None]
    returning = [r for r in (inbound, last) if r is not None]
    board = going[0] if going else None
    out_bus = _with_booking(outbound_bus(check, board), party, booking)
    outbound_rides = ride_list(check, going, party)
    card.update({
        "cost": {
            "transit": check.cost.transit,
            "admission": check.cost.admission,
            # 예산과 견주는 값은 transit뿐이다. 식비는 카드에 없다
            "total": check.cost.transit + check.cost.admission,
            "is_estimate": check.cost.is_estimate,
        },
        "duration_min": int((tl[-1].end_at - tl[0].start_at).total_seconds() // 60) if tl else 0,
        # 대전 시내 코스는 출발역 데이터가 없어 '대전 시내'로 둔다 (제안)
        "depart_terminal": board.from_terminal if board else f"{plan.region} 시내",
        "outbound_bus": out_bus,
        "outbound_rides": outbound_rides,
        "return_rides": ride_list(check, returning, party),
        "return_time": _iso(ret_leg.start_at) if ret_leg is not None else None,
        "leave_last_place_by": _iso(check.leave_last_place_by),
        "return_alert_at": _iso(check.return_alert_at),
        "booking_recommended": any(needs_booking(r["mode"], booking) for r in outbound_rides),
        "risk_flags": list(risk_flags),  # 도착 가능 판정 (app/reachability.py)
        "transit_is_estimate": any(t.is_estimate for t in moves),
    })
    return card
