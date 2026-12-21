"""열린 단계의 '탈 버스 번호' (B9-2 ②').

외부 API 없이 장소의 하차 정류장 칸(nearest_stop) 글에서 번호만 뽑는다.
- 정류장 이름·거리·주소는 내보내지 않는다 (하차 정류장은 도착 전 숨김 대상). 번호만 화이트리스트로 통과시킨다:
  (급행|광역|마을|외곽|특구|지선|간선|순환|A)? + 숫자 1~4자리 + (-숫자 1~2자리)?
  계약 TripStepOpen.bus_numbers pattern과 같다.
- '번' 바로 앞의 번호 목록만 읽는다:
  "30-1·211·407번", "(852번 간선, 862·862(단)·863번 순환)", "221/279/801번".
  주소·출구는 버린다: "진잠로140번길", "3번 출구", "번지". 앞에 글자가 붙은 숫자("로140")도 버린다.
- '확인 필요'·'미확인'·'택시 권장'이 적힌 메모는 번호가 있어도 믿지 않고 빈 목록이다.
- BRT B1·B2처럼 대전 → 세종 접근 노선(B…)은 넣지 않는다. 시외 구간은 카드 outbound_bus 문구를 쓴다.
- 장소 이름에 들어 있는 번호는 버린다.
요청 때마다 계산한다 (DB 컬럼 없음). 숨김 판단은 app/services/trips.py serialize_public_step 한 곳에서만.
"""

from __future__ import annotations

import re

PREFIX = "급행|광역|마을|외곽|특구|지선|간선|순환|A"
_NUM = rf"(?:(?:{PREFIX})\s?)?\d{{1,4}}(?:-\d{{1,2}})?(?:\(단\))?"
_LIST = re.compile(rf"(?<![가-힣A-Za-z0-9.\-])({_NUM}(?:\s*[·/,]\s*{_NUM})*)\s*번(?!\s*(?:길|출구|지|째))")
_ONE = re.compile(_NUM)
VALID = re.compile(rf"^(?:{PREFIX})?[0-9]{{1,4}}(?:-[0-9]{{1,2}})?$")
DOUBT = ("확인 필요", "미확인", "택시 권장")


def bus_numbers(stop_text: str | None, place_name: str | None = None) -> list[str]:
    """하차 정류장 칸 글 → 버스 번호 목록 (순서 유지, 중복 없음). 못 뽑으면 []."""
    if not stop_text or any(w in stop_text for w in DOUBT):
        return []
    name = place_name or ""
    out: list[str] = []
    for m in _LIST.finditer(stop_text):
        for raw in _ONE.findall(m.group(1)):
            n = raw.replace("(단)", "").replace(" ", "")
            if VALID.match(n) and n not in out and n not in name:
                out.append(n)
    return out
