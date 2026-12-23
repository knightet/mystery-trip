"""퀴즈 정답 판정 (AI를 부르지 않는다: 바로 답하고, 같은 답에는 늘 같은 결과).

여행자는 정답 글자를 똑같이 적지 않는다. 뜻이 같으면 맞다고 본다:
- 말끝과 머리말: '김구입니다', '정답은 김구' = 김구
- 숫자 정답은 수를 비교한다: '5.6', '5600m' = 5.6km, '다섯 개' = 5개, '3000만' = 약 3천만 톤.
  단위를 적었는데 종류가 다르면 틀림이다 (275km ≠ 275m).
- 다른 이름: data/quiz_aliases.csv (answer, also). '구석기' = 구석기시대
- 긴 낱말(MIN_TYPO_LEN자 이상)의 자모 하나 오타. 문제에 이미 나온 낱말은 오타로 봐주지 않는다.
답을 두 개 걸치면('느티나무 아니면 은행나무') 맞다고 하지 않는다.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from app.paths import REPO_ROOT

QUIZ_ALIASES_CSV = REPO_ROOT / "data" / "quiz_aliases.csv"
MAX_ANSWER_LEN = 200  # 이보다 긴 글은 답으로 보지 않는다 (앱 입력 칸은 100자)
MIN_TYPO_LEN = 4  # 짧은 낱말은 자모 하나로 다른 말이 된다 (사신도·산신도)

HEDGE = re.compile(r"아니면|또는|혹은|이거나|아니고|아니라|아닌|아님|\bor\b|\?.*\?")
HEADS = ("정답은", "정답", "답은", "아마도", "아마")
TAILS = ("인것같습니다", "인것같아요", "인것같다", "인것같은데", "같습니다", "같아요",
         "라고생각합니다", "라고생각해요",
         "이라는뜻", "라는뜻", "는뜻", "뜻", "입니다", "이에요", "이예요", "예요", "에요", "이요", "이다",
         "인가요", "인가", "인듯", "이", "요", "임", "선생님", "선생", "님")

_HEAD = re.compile(rf"^(?:(?:{'|'.join(HEADS)})[:,.]?)+")

# ---------------------------------------------------------------- 글자
_PAREN = re.compile(r"[(（](.*?)[)）]")


def _squash(s: str) -> str:
    """공백·대소문자 무시 (계약 MissionRequest.answer). 기호는 남긴다."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).casefold()


def _flat(s: str) -> str:
    """글자와 숫자만."""
    return "".join(ch for ch in _squash(s) if ch.isalnum())


def _readings(answer: str) -> set[str]:
    """여행자 답에서 머리말·말끝을 하나씩 떼어 본 꼴들."""
    out, todo = set(), [_flat(answer)]
    while todo:
        s = todo.pop()
        if not s or s in out:
            continue
        out.add(s)
        todo += [s[len(h):] for h in HEADS if s.startswith(h)]
        todo += [s[: -len(t)] for t in TAILS if s.endswith(t)]
    return out


def _pieces(accepted: str) -> list[str]:
    """'으뜸(첫째)' → 으뜸·첫째, '사마왕, 무령왕' → 각각."""
    outside = _PAREN.sub("", accepted)
    return [p for p in [*re.split(r"[,/]", outside), *_PAREN.findall(accepted)] if p.strip()]


# ---------------------------------------------------------------- 숫자
_DIGIT = {c: i for i, c in enumerate("영일이삼사오육칠팔구")} | {"공": 0}
_SMALL = {"십": 10, "백": 100, "천": 1000}
_BIG = {"만": 10**4, "억": 10**8}
_ONES = {"하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4, "다섯": 5, "여섯": 6,
         "일곱": 7, "여덟": 8, "아홉": 9}
_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70,
         "여든": 80, "아흔": 90}
_NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[십백천만억](?:\d+)?)*")
_SINO = re.compile(r"[영공일이삼사오육칠팔구십백천만억]+")
_NATIVE = re.compile(rf"({'|'.join(_TENS)})?({'|'.join(sorted(_ONES, key=len, reverse=True))})?")
_ABOUT = re.compile(r"^(?:약|제|총|모두|대략)+")

# 단위: 같은 줄은 같은 단위. 길이는 m으로 바꿔 비교한다
_UNITS = {"m": ("미터", "m"), "km": ("킬로미터", "킬로", "km", "k"), "년": ("년",),
          "명": ("명", "인", "사람"), "호": ("호", "번"), "개": ("개", "곳", "군데", "가지"),
          "톤": ("톤", "t"), "일": ("일",), "살": ("살", "세"),
          "kg": ("킬로그램", "kg"), "cm": ("센티미터", "센티", "cm"), "원": ("원",), "층": ("층",)}
_NOT_UNIT = re.compile(r"인가|인것|인듯|일까|일것|일듯")
_LENGTH = {"m": 1.0, "km": 1000.0, "cm": 0.01}
_GAP = re.compile(r"(?<=\d)\s+(?=\d)")
_JOINTS = re.compile(r"부터|까지|에서|이랑|하고|그리고|과|와|및|장날|장|날|[^0-9a-z가-힣]")


def _value(text: str) -> float:
    """'3천만' → 30000000, '칠백' → 700, '1,234' → 1234."""
    total = section = 0.0
    num: float | None = None
    for tok in re.findall(r"\d+(?:\.\d+)?|\D", text.replace(",", "")):
        if tok in _SMALL:
            section += (1 if num is None else num) * _SMALL[tok]
            num = None
        elif tok in _BIG:
            total += (section + (num or 0) or 1) * _BIG[tok]
            section, num = 0.0, None
        else:
            num = float(tok) if tok[0].isdigit() else (num or 0) * 10 + _DIGIT[tok]
    return total + section + (num or 0)


def _unit(rest: str) -> str | None:
    if _NOT_UNIT.match(rest):  # '17인가요'의 인은 사람 수가 아니다
        return None
    latin = re.match(r"[a-z]+", rest)
    word = latin.group() if latin else rest
    for unit, names in _UNITS.items():
        if any(word == n if latin else word.startswith(n) for n in names):
            return unit
    return None


def _ends_number(rest: str) -> bool:
    """글자로 쓴 수 뒤에는 단위나 말끝만 온다. '사신도'의 사는 4가 아니다."""
    return rest in ("", *TAILS) or _unit(rest) is not None


def _numbers(text: str, spelled: bool = False) -> tuple[list[tuple[float, str]], str]:
    """[(수, 그 뒤 글자)]와 수 앞의 글자. spelled면 '다섯 개', '칠백 명'처럼 글자로 쓴 수도 읽는다."""
    s = _ABOUT.sub("", _squash(text))
    found = list(_NUMBER.finditer(s))
    if found:
        ends = [m.start() for m in found[1:]] + [len(s)]
        pairs = [(_value(m.group()), s[m.end():e]) for m, e in zip(found, ends, strict=True)]
        return pairs, s[: found[0].start()]
    if spelled:
        native, sino = _NATIVE.match(s), _SINO.match(s)
        if native and native.group() and _ends_number(s[native.end():]):
            return [(float(_TENS.get(native[1], 0) + _ONES.get(native[2], 0)), s[native.end():])], ""
        if sino and _ends_number(s[sino.end():]):
            return [(_value(sino.group()), s[sino.end():])], ""
    return [], s


def _same_number(got: float, want: float) -> bool:
    """소수 정답은 반올림해 적어도 된다 (454.3 → 454). 1% 넘게 달라지면 안 된다 (5.6 → 6)."""
    if abs(got - want) < 1e-6:
        return True
    return any(abs(got - round(want, d)) < 1e-6 for d in (0, 1)) and abs(got - want) <= abs(want) * 0.01


def _number_match(answer: str, piece: str) -> bool:
    wants, _ = _numbers(piece)
    gots, before = _numbers(_HEAD.sub("", _squash(answer)), spelled=True)
    if not gots or before:
        return False
    if len(wants) == 1:
        if len(gots) != 1:
            return False
        (got, rest), (want, want_rest) = gots[0], wants[0]
        unit, want_unit = _unit(rest), _unit(want_rest)
        if unit in _LENGTH and want_unit in _LENGTH:
            scale = _LENGTH[unit] / _LENGTH[want_unit]
            return _same_number(round(got * scale, 6), want)
        return _same_number(got, want) and (unit is None or want_unit is None or unit == want_unit)
    # '2 7'처럼 띄어 쓴 두 수를 27로 붙여 읽지 않는다
    gots, _ = _numbers(_HEAD.sub("", _squash(_GAP.sub("·", answer))), spelled=True)
    want_set = sorted(w for w, _ in wants)
    got_set = sorted(g for g, _ in gots)
    if len(gots) == 1:
        got, rest = gots[0]
        if "~" in piece:  # 475~538년 = 63년
            return len(wants) == 2 and got == want_set[1] - want_set[0] and _unit(rest) == _unit(wants[1][1])
        got_set = sorted(float(x) for x in f"{got:g}".split("."))  # '2.7' = 2·7
    return got_set == want_set and all(_ends_number(_JOINTS.sub("", r)) or _unit(r) for _, r in gots)


# ---------------------------------------------------------------- 다른 이름 · 오타
@lru_cache
def load_aliases(path: Path = QUIZ_ALIASES_CSV) -> dict[str, tuple[str, ...]]:
    """정답 → 같은 답으로 볼 말들. '*'는 아무 글자나 (학교*많). 파일이 없으면 빈 표."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {_squash(r["answer"]): tuple(a.strip() for a in r["also"].split("|") if a.strip())
                for r in csv.DictReader(f)}


def _alias_match(reading: str, alias: str) -> bool:
    return re.fullmatch(".*".join(re.escape(_flat(p)) for p in alias.split("*")), reading) is not None


def _jamo(s: str) -> str:
    return unicodedata.normalize("NFD", s)


def _one_edit(a: str, b: str) -> bool:
    """자모 하나를 넣거나 빼거나 바꾸면 같아지나."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:]


def _typo(reading: str, want: str, prompt: str) -> bool:
    if len(want) < MIN_TYPO_LEN or reading in _flat(prompt) or any(c.isdigit() for c in reading + want):
        return False
    return _one_edit(_jamo(reading), _jamo(want))


def is_correct(answer: str, accepted: list[str], prompt: str = "") -> bool:
    """여행자 답이 정답 중 하나와 같은 뜻인가. prompt는 문제 글 (오타 봐주기에서만 쓴다)."""
    if len(answer) > MAX_ANSWER_LEN or not _flat(answer):
        return False
    if any(_squash(answer) == _squash(a) for a in accepted):
        return True
    if HEDGE.search(answer):
        return False
    readings = _readings(answer)
    for a in accepted:
        outside = _PAREN.sub("", a)
        numbers, before = _numbers(outside)
        if numbers and not before:
            if _number_match(answer, outside):
                return True
            continue
        for want in map(_flat, _pieces(a)):
            if any(c.isdigit() for c in want):  # '컬링장 (2면)'의 2면은 정답이 아니라 설명이다
                continue
            if want in readings or any(_typo(r, want, prompt) for r in readings):
                return True
        if any(_alias_match(r, alias) for alias in load_aliases().get(_squash(a), ()) for r in readings):
            return True
    return False
