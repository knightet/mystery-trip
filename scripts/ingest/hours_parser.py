"""노션 장소 풀의 운영시간·입장 마감·휴무 글을 place_hours / closure_rules 행으로 나눈다.

규칙과 기대 결과: docs/sample_strings.md (B3 완료 확인 = 그 문서의 예시 20개가 기대대로 나뉨).
믿을 만하게 나눌 수 없으면 행을 만들지 않고 failure로 돌려준다 (사람이 고침).
DB·네트워크를 쓰지 않는 순수 함수만 둔다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

WEEKDAY = {"월": 1, "화": 2, "수": 3, "목": 4, "금": 5, "토": 6, "일": 7}
ORDINAL = {"첫째": 1, "둘째": 2, "셋째": 3, "넷째": 4, "다섯째": 5}
TIME = r"(\d{1,2}:\d{2})"
RANGE = TIME + r"\s*~\s*" + TIME

# 이 말이 있으면 시각을 고를 근거가 없다 → 통째로 parse_failures
FAIL_WORDS = ["출처 간 차이", "출처끼리 다름", "엇갈림", "점포별", "가게별", "확인 필요", "미표기"]
# 담을 칸이 없는 문구 (행은 넣고 부분 파싱으로 남김)
NOTE_PATTERNS = [r"재료 소진 시 조기 마감", r"매시 \d+분부터 \d+분 정빙"]

HOUR_DEFAULTS = {
    "season": "동절기", "months": None, "weekdays": None, "includes_holidays": False,
    "always_open": False, "open_time": None, "close_time": None, "last_entry": None,
    "last_entry_offset_min": None, "area": None, "note": None,
}
RULE_DEFAULTS = {
    "rule_type": None, "weekday": None, "nth_week": None, "month": None, "month_days": None,
    "holiday_names": None, "holiday_scope": None, "except_weekdays": None,
    "start_date": None, "end_date": None, "shift_if_holiday": False, "area": None, "note": None,
}


@dataclass
class ParseResult:
    open_all_year: bool | None = None
    place_hours: list[dict] = field(default_factory=list)
    closure_rules: list[dict] = field(default_factory=list)
    failed: bool = False  # True = 행을 하나도 넣지 않음
    issues: list[tuple[str, str]] = field(default_factory=list)  # (칸, 이유)

    @property
    def partial(self) -> bool:
        return not self.failed and bool(self.issues)


def _clip(t: str | None) -> str | None:
    """'24:00'처럼 하루를 넘는 닫는 시각은 23:59로 넣는다 (Python time은 24시를 못 담는다)."""
    return "23:59" if t and int(t[:2]) >= 24 else t


def hour_row(**kw) -> dict:
    row = {**HOUR_DEFAULTS, **kw}
    for k in ("open_time", "close_time", "last_entry"):
        row[k] = _clip(row[k])
    return row


def rule_row(**kw) -> dict:
    return {**RULE_DEFAULTS, **kw}


# ---------------------------------------------------------------- 글 나누기
def split_top(text: str, seps: str = ",/") -> list[str]:
    """괄호 밖의 쉼표·빗금·'. '에서만 자른다."""
    parts, buf, depth = [], [], 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0 and (ch in seps or (ch == "." and (i + 1 == len(text) or text[i + 1] == " "))):
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def strip_parens(text: str) -> tuple[str, list[str]]:
    """맨 바깥 괄호 내용을 떼어 낸다."""
    inner, out, buf, depth = [], [], [], 0
    for ch in text:
        if ch == "(":
            if depth == 0:
                buf = []
            else:
                buf.append(ch)
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
            if depth == 0:
                inner.append("".join(buf))
            else:
                buf.append(ch)
        elif depth > 0:
            buf.append(ch)
        else:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip(), inner


def month_range(a: int, b: int) -> list[int]:
    out, m = [], a
    while True:
        out.append(m)
        if m == b:
            return out
        m = m % 12 + 1


def season_of(months: list[int]) -> str:
    return "동절기" if (12 in months or 1 in months) else "하절기"


def weekday_spec(spec: str) -> tuple[list[int] | None, bool]:
    """'평일', '주말', '화~일', '토·일·공휴일', '토' → (요일 목록, 공휴일 포함)."""
    hol = "공휴일" in spec
    spec = spec.replace("·공휴일", "").replace("공휴일", "").strip("· ")
    if spec == "평일":
        return [1, 2, 3, 4, 5], hol
    if spec == "주말":
        return [6, 7], hol
    m = re.fullmatch(r"([월화수목금토일])~([월화수목금토일])", spec)
    if m:
        a, b = WEEKDAY[m.group(1)], WEEKDAY[m.group(2)]
        return list(range(a, b + 1)), hol
    if spec and all(c in WEEKDAY for c in spec.split("·")):
        return [WEEKDAY[c] for c in spec.split("·")], hol
    return None, hol


WD_SPEC = r"(평일|주말|[월화수목금토일]~[월화수목금토일](?:·공휴일)?|[월화수목금토일](?:·[월화수목금토일])*(?:·공휴일)?)"


# ---------------------------------------------------------------- 운영시간
def _split_breaks(rows: list[dict], b_open: str, b_close: str) -> list[dict]:
    out = []
    for r in rows:
        if r["open_time"] and r["open_time"] < b_open and b_close < r["close_time"]:
            out.append({**r, "close_time": b_open})
            out.append({**r, "open_time": b_close})
        else:
            out.append(r)
    return out


def _parse_hours(text: str, res: ParseResult) -> list[dict]:
    rows: list[dict] = []
    area_carry: str | None = None
    notes_all: list[str] = []
    for clause in split_top(text):
        if re.search(r"휴[관무]", clause) and not re.search(RANGE, clause.split("휴")[0]):
            # 휴무 문장. 괄호 속 '정빙' 같은 메모만 챙긴다
            for p in NOTE_PATTERNS:
                m = re.search(p, clause)
                if m:
                    notes_all.append(m.group(0))
            continue
        main, parens = strip_parens(clause)
        # 단독 메모 문장 → 마지막 행
        note_hit = next((re.search(p, main) for p in NOTE_PATTERNS if re.search(p, main)), None)
        if note_hit and not re.search(RANGE, main):
            if rows:
                rows[-1]["note"] = note_hit.group(0)
            continue
        # 단독 브레이크 문장
        m = re.match(r"(?:브레이크\s*타임|브레이크|휴게|준비\s*시간)\s*" + RANGE, main)
        if m:
            rows = _split_breaks(rows, m.group(1), m.group(2))
            continue
        months = None
        m = re.match(r"(?:동절기\s*)?\(?(\d{1,2})~(\d{1,2})월\)?\s*", main)
        if m:
            months = month_range(int(m.group(1)), int(m.group(2)))
            main = main[m.end():]
        for p in parens:  # 뒤에 붙은 "(11~2월)"
            mm = re.fullmatch(r"\s*(\d{1,2})~(\d{1,2})월\s*", p)
            if mm:
                months = month_range(int(mm.group(1)), int(mm.group(2)))
        m = re.search(r"(?:^|\s)(?:([가-힣]+)\s+)?(?:" + WD_SPEC + r"\s+)?" + RANGE, main)
        if not m:
            if re.search(r"상시|연중무휴 개방", main) and not rows:
                rows.append(hour_row(always_open=True))
            continue
        area, spec, o, c = m.group(1), m.group(2), m.group(3), m.group(4)
        if area and (area in ("동절기", "하절기", "매일") or weekday_spec(area)[0]):  # '매일'은 구역이 아님
            spec, area = spec or area, None
        if area:
            area_carry = area
        else:
            area = area_carry
        wds, hol = weekday_spec(spec) if spec else (None, False)
        base = hour_row(
            season=season_of(months) if months else "동절기",
            months=months, weekdays=wds, includes_holidays=hol,
            open_time=o.zfill(5), close_time=c.zfill(5), area=area,
        )
        new = [base]
        extra: list[dict] = []
        for p in parens:
            ps = p.strip()
            mm = re.fullmatch(r"(\d{1,2})~(\d{1,2})월\s+" + RANGE, ps)
            if mm:  # "(3~10월 10:00~19:00)" → 다른 계절 행
                ms = month_range(int(mm.group(1)), int(mm.group(2)))
                extra.append(hour_row(season=season_of(ms), months=ms, open_time=mm.group(3).zfill(5),
                                     close_time=mm.group(4).zfill(5), area=area))
                continue
            mm = re.fullmatch(r"(?:휴게|브레이크\s*타임|브레이크|준비\s*시간)\s+(.+)", ps)
            if mm:  # "(휴게 12:00~13:00, 18:00~19:00)", "(브레이크 15:00~17:00)"
                for b in re.finditer(RANGE, mm.group(1)):
                    new = _split_breaks(new, b.group(1).zfill(5), b.group(2).zfill(5))
                continue
            mm = re.fullmatch(RANGE + r"\s*[가-힣]*\s*휴게,\s*([가-힣]+)만", ps)
            if mm:  # "(18:00~19:00 저녁 휴게, 전시실만)" → 구역 행만 나눔
                sub = hour_row(**{**base, "area": mm.group(3), "last_entry": None})
                extra.extend(_split_breaks([sub], mm.group(1).zfill(5), mm.group(2).zfill(5)))
                continue
            mm = re.fullmatch(r"([가-힣]+)\s+" + RANGE, ps)
            if mm:  # "(어린이자료실 09:00~18:00)"
                extra.append(hour_row(season=base["season"], months=months, area=mm.group(1),
                                     open_time=mm.group(2).zfill(5), close_time=mm.group(3).zfill(5)))
                continue
            mm = re.search(r"(?:주문|입장|매표)\s*마감\s*" + TIME, ps)
            if mm:
                for r in new:
                    r["last_entry"] = mm.group(1).zfill(5)
        rows.extend(new)
        rows.extend(extra)
    for r in rows:
        if notes_all:
            r["note"] = notes_all[0]
    return rows


def _apply_last_entry(last: str | None, rows: list[dict], res: ParseResult) -> None:
    if not last or not rows:
        return
    last = last.strip()
    times = re.findall(r"(?:^|\s)(" + WD_SPEC + r")\s+" + TIME, last)
    if times:  # "평일 14:30 / 토 15:30 (주문 마감)"
        for spec, t in [(g[0], g[-1]) for g in times]:
            wds, _ = weekday_spec(spec)
            for r in rows:
                if r["weekdays"] == wds:
                    r["last_entry"] = t.zfill(5)
        return
    m = re.match(r"\s*" + TIME, last)
    if m:
        t = m.group(1).zfill(5)
        targets = [r for r in rows if r["area"] is None and r["season"] == "동절기" and not r["always_open"]]
        for r in targets:
            if r["open_time"] <= t <= r["close_time"]:
                r["last_entry"] = t
        return
    m = re.search(r"종료\s*(\d+)분\s*전", last)
    if m:
        for r in rows:
            if r["area"] is None and r["season"] == "동절기":
                r["last_entry_offset_min"] = int(m.group(1))
        return
    res.issues.append(("입장 마감", "입장 마감 글을 못 읽음"))


# ---------------------------------------------------------------- 휴무
def _closure_from_text(text: str, rules: list[dict]) -> None:
    t = text
    shift_note = None
    if re.search(r"공휴일이면\s*다음\s*첫\s*평일", t):
        shift_note = "공휴일이면 다음 첫 평일"
    shift = bool(re.search(r"공휴일이면\s*다음", t))
    t = re.sub(r"\(?(?:[월화수목금토일]요일이\s*)?공휴일이면\s*다음\s*(?:첫\s*평일|날)"
               r"(?:\s*[월화수목금토일]요일)?\s*(?:휴관|휴무)?\)?", " ", t)

    for m in re.finditer(r"([월화수목금토일])요일\s*뺀\s*공휴일", t):
        rules.append(rule_row(rule_type="holiday", except_weekdays=[WEEKDAY[m.group(1)]]))
    t = re.sub(r"[월화수목금토일]요일\s*뺀\s*공휴일", " ", t)

    ords = "|".join(ORDINAL)
    for m in re.finditer(rf"((?:{ords})(?:·(?:{ords}))*)\s*([월화수목금토일])요일", t):
        nth = [ORDINAL[o] for o in m.group(1).split("·")]
        rules.append(rule_row(rule_type="nth_weekday", weekday=WEEKDAY[m.group(2)], nth_week=nth))
    t = re.sub(rf"(?:{ords})(?:·(?:{ords}))*\s*[월화수목금토일]요일", " ", t)

    for m in re.finditer(r"(?:매달|매월)\s*(\d{1,2})~(\d{1,2})일", t):
        rules.append(rule_row(rule_type="month_days",
                              month_days=list(range(int(m.group(1)), int(m.group(2)) + 1))))
    t = re.sub(r"(?:매달|매월)\s*\d{1,2}~\d{1,2}일", " ", t)
    # "매월 10·20·30일" (금산인삼약초시장처럼 날짜를 나열한 휴장일)
    for m in re.finditer(r"(?:매달|매월)\s*(\d{1,2}(?:\s*[·,]\s*\d{1,2})*)일", t):
        rules.append(rule_row(rule_type="month_days",
                              month_days=[int(d) for d in re.split(r"\s*[·,]\s*", m.group(1))]))
    t = re.sub(r"(?:매달|매월)\s*\d{1,2}(?:\s*[·,]\s*\d{1,2})*일", " ", t)

    for m in re.finditer(r"(\d{4})년\s*(\d{1,2})월\s*휴[관무]\s*([\d·]+)일", t):
        y, mo = int(m.group(1)), int(m.group(2))
        for d in m.group(3).split("·"):
            iso = f"{y:04d}-{mo:02d}-{int(d):02d}"
            rules.append(rule_row(rule_type="date_range", start_date=iso, end_date=iso))
    t = re.sub(r"\d{4}년\s*\d{1,2}월\s*휴[관무]\s*[\d·]+일", " ", t)

    if re.search(r"공휴일\s*다음\s*날", t):
        rules.append(rule_row(rule_type="after_holiday"))
    t = re.sub(r"공휴일\s*다음\s*날", " ", t)

    if re.search(r"1월\s*1일|1/1|신정", t):
        rules.append(rule_row(rule_type="fixed_date", month=1, month_days=[1]))
    if re.search(r"설|추석|명절", t):
        m = re.search(r"(?:설날?·추석날?|명절(?:·신정)?)\s*(당일|연휴)", t)
        rules.append(rule_row(rule_type="named_holiday", holiday_names=["seollal", "chuseok"],
                              holiday_scope=m.group(1) if m else None))
    t = re.sub(r"1월\s*1일|1/1|명절|신정|설날?|추석날?", " ", t)

    for m in re.finditer(r"((?:[월화수목금토일]·)*[월화수목금토일])요일", t):
        for c in m.group(1).split("·"):
            wd = WEEKDAY[c]
            if not any(r["rule_type"] == "weekday" and r["weekday"] == wd for r in rules):
                rules.append(rule_row(rule_type="weekday", weekday=wd,
                                      shift_if_holiday=shift, note=shift_note if shift else None))
    t = re.sub(r"(?:[월화수목금토일]·)*[월화수목금토일]요일", " ", t)
    # "월 휴무", "매주 화 휴무"처럼 '요일' 없이 쓴 것
    for m in re.finditer(r"(?:^|[\s·:])((?:[월화수목금토일]·)*[월화수목금토일])\s*휴[무관]", t):
        for c in m.group(1).split("·"):
            wd = WEEKDAY[c]
            if not any(r["rule_type"] == "weekday" and r["weekday"] == wd for r in rules):
                rules.append(rule_row(rule_type="weekday", weekday=wd, shift_if_holiday=shift,
                                      note=shift_note if shift else None))
    t = re.sub(r"(?:^|[\s·:])(?:[월화수목금토일]·)*[월화수목금토일]\s*휴[무관]", " ", t)

    if "공휴일" in t:
        rules.append(rule_row(rule_type="holiday"))


def _closure_from_field(off: list[str], rules: list[dict]) -> None:
    for v in off:
        if v in WEEKDAY:
            rules.append(rule_row(rule_type="weekday", weekday=WEEKDAY[v]))
        elif v == "명절·신정":
            rules.append(rule_row(rule_type="fixed_date", month=1, month_days=[1]))
            rules.append(rule_row(rule_type="named_holiday", holiday_names=["seollal", "chuseok"]))


def _order_rules(rules: list[dict]) -> list[dict]:
    order = ["weekday", "nth_weekday", "month_days", "after_holiday", "holiday",
             "fixed_date", "named_holiday", "date_range"]
    return sorted(rules, key=lambda r: order.index(r["rule_type"]))


# ---------------------------------------------------------------- 진입점
def parse_place(hours: str | None, last: str | None, off: list[str] | None) -> ParseResult:
    res = ParseResult()
    hours = (hours or "").strip()
    off = off or []

    if not hours or hours.startswith("확인 필요"):
        if off:  # 휴무 칸만 있는 경우
            _closure_from_field(off, res.closure_rules)
            res.open_all_year = False if res.closure_rules else None
        return res

    # 12/21 팀 결정(이태희): "상시 개방 = 언제나 엶". 괄호 밖에 '상시'가 있으면 구역·가게별 메모가 있어도
    # 장소 전체를 always_open으로 본다. 휴무 칸은 체험관 같은 일부 구역 기준일 수 있어 쓰지 않는다.
    if re.search(r"상시", re.sub(r"\([^)]*\)", "", hours)):
        res.place_hours = [hour_row(always_open=True)]
        res.open_all_year = True
        if re.search(RANGE, hours) or off or any(w in hours for w in FAIL_WORDS):
            res.issues.append(("동절기 운영시간", "상시 개방으로 봄 — 구역·가게별 시각과 휴무 칸은 넣지 않음 (12/21 팀 결정)"))
        return res

    for w in FAIL_WORDS:
        if w in hours:
            res.failed = True
            res.issues.append(("동절기 운영시간", f"'{w}' — 시각을 고를 근거가 없음"))
            return res

    # 담을 칸이 없는 문구 → 부분 파싱
    work = hours
    m = re.search(r"([가-힣]+(?:·[가-힣]+)*\s*당일은\s*\d{1,2}:\d{2}부터\s*개방)[^.]*", work)
    if m:
        res.issues.append(("동절기 운영시간", "특정일 늦은 개방: " + m.group(1)))
        work = work.replace(m.group(0), "")
    m = re.search(r"[^.]*\d{4}\.\d{1,2}\.\d{1,2}~\d{4}\.\d{1,2}\.\d{1,2}[^.]*만 운영[^.]*", work)
    if m:
        res.issues.append(("동절기 운영시간", "부분 운영 기간: " + m.group(0).strip(" ,.")))
        work = work.replace(m.group(0), "")
    area_exc = re.search(r"\(([가-힣\s]+?)는\s*([월화수목금토일]요일)만\s*휴무\)", work)
    if area_exc:
        res.issues.append(("휴무", "구역 예외: " + area_exc.group(1).strip() + "는 " + area_exc.group(2) + "만 휴무"))
        work = work.replace(area_exc.group(0), "")

    if "연중무휴" in re.sub(r"\([^)]*\)", "", work):  # 괄호 속 "관광공사는 연중무휴" 같은 다른 출처 메모는 안 봄
        res.open_all_year = True
        mm = re.search(r"\(단,[^)]*\)", work)
        if mm:
            if "매년 다름" in mm.group(0) or "날짜" in mm.group(0):
                res.issues.append(("동절기 운영시간", "예외 휴무일 날짜 모름"))
            work = work.replace(mm.group(0), "")

    res.place_hours = _parse_hours(work, res)
    if not res.place_hours:
        res.failed = True
        res.issues.append(("동절기 운영시간", "시각을 못 찾음"))
        res.open_all_year = None
        return res
    _apply_last_entry(last, res.place_hours, res)

    if res.open_all_year is True:
        return res

    # 휴무 문장: '휴관/휴무'가 든 문장에서 시각 구간이 없는 조각만 모은다
    pieces = []
    for sent in split_top(work, seps="/"):
        if not re.search(r"휴[관무]", sent):
            continue
        for part in split_top(sent, seps=","):
            if re.search(RANGE, strip_parens(part)[0]):
                continue
            main, parens = strip_parens(part)
            keep = [f"({x})" for x in parens if not re.search(RANGE, x)]
            pieces.append(" ".join([main, *keep]))
    closure_text = " ".join(pieces)
    if closure_text:
        rules: list[dict] = []
        _closure_from_text(closure_text, rules)
        if area_exc:
            for r in rules:
                if r["rule_type"] == "holiday":
                    r["note"] = area_exc.group(1).strip() + "는 " + area_exc.group(2) + "만 휴무"
        # 휴무 칸과 원문 비교 (원문 우선)
        has_holiday = any(r["rule_type"] == "holiday" for r in rules)
        if "명절·신정" in off and not has_holiday and not any(r["rule_type"] == "named_holiday" for r in rules):
            res.issues.append(("휴무", "칸끼리 다름: 설·추석 (원문 기준으로 넣음)"))
        text_wds = {r["weekday"] for r in rules if r["rule_type"] in ("weekday", "nth_weekday")}
        missing = [v for v in off if v in WEEKDAY and WEEKDAY[v] not in text_wds]
        if missing:
            res.issues.append(("휴무", "칸끼리 다름: 칸에만 " + "·".join(missing)))
        res.closure_rules = _order_rules(rules)
    else:
        _closure_from_field(off, res.closure_rules)
    res.open_all_year = True if res.open_all_year else (False if res.closure_rules else None)
    return res
