"""대화로 일정 바꾸기의 답 문장 (12/23, decisions.md '대화로 일정 바꾸기').

AI가 쓴 글은 알아들었다는 한 문장(echo)뿐이고, 무엇이 바뀌는지는 여기 준비한 문장으로만 말한다.
장소 이름은 넣지 않는다 (공개 방식과 상관없이). FULL 여행의 새 장소 이름은 제안 카드에만 있다.
"""

from __future__ import annotations

TEXT: dict[str, dict[str, str]] = {
    "SWAP": {
        "ko": "{seq}번 장소를 다른 곳으로 바꿔 볼까요? 돌아가는 시간에도 맞아요.",
        "en": "Shall we swap stop {seq} for another place? You'll still be back on time.",
    },
    "DROP": {
        "ko": "{seq}번 장소를 뺄까요? 돌아가는 시간에도 맞아요.",
        "en": "Shall we drop stop {seq}? You'll still be back on time.",
    },
    # 제안 뒤에 붙인다: 돌아오는 차가 달라질 때만 (표를 이미 샀을 수 있다)
    "RIDE": {
        "ko": "돌아오는 차는 {before} 대신 {after} 차로 바뀌어요.",
        "en": "Your ride back changes from {before} to {after}.",
    },
    "RIDE_OTHER": {
        "ko": "돌아오는 차도 다른 차로 바뀌어요.",
        "en": "Your ride back also changes.",
    },
    "TICKET": {
        "ko": "표를 이미 샀다면 먼저 확인해 주세요.",
        "en": "If you've already bought tickets, check them first.",
    },
    "UNCLEAR": {
        "ko": "어떻게 바꿔 드릴까요? 아직 안 간 장소를 다른 곳으로 바꾸거나, 한 곳을 뺄 수 있어요.",
        "en": "How should we change it? I can swap a stop you haven't reached yet, or drop one.",
    },
    "NO_MATCH": {
        "ko": "그 조건에 맞는 곳은 지금 없어요. 조건 없이 다른 곳으로 볼까요?",
        "en": "Nothing fits that right now. Shall I look for any other place instead?",
    },
    "NO_MORE": {
        "ko": "지금 갈 수 있는 다른 곳은 다 보여 드렸어요. 마지막에 보여 드린 곳으로는 아직 바꿀 수 있어요.",
        "en": "I've shown you every other place for now. You can still take the last one.",
    },
    "OFF_TOPIC": {
        "ko": "저는 일정 바꾸는 일만 도와드릴 수 있어요. 장소를 바꾸거나 빼고 싶으면 말해 주세요.",
        "en": "I can only help with changing your plan. Tell me if you'd like to swap or drop a stop.",
    },
    "SECRET": {
        "ko": "그건 도착하면 열려요! 대신 장소를 바꾸거나 빼는 건 도와드릴 수 있어요.",
        "en": "That opens when you arrive! I can still swap or drop a stop for you.",
    },
    "LAST_ONE": {
        "ko": "지금 가는 곳이 마지막 장소예요. 가지 않으려면 '이 장소 건너뛰기'를 눌러 주세요.",
        "en": "This is your last stop. If you'd rather not go, tap 'Skip this stop'.",
    },
    # 통과한 안이 없을 때: 검증 규칙의 종류만 보고 고른다 (message_ko에는 장소 이름이 있어 쓰지 않는다)
    "RETURN": {
        "ko": "지금 바꾸면 돌아가는 시간에 맞추기 어려워요. 원래 일정이 그대로 있어요.",
        "en": "Changing that now would make you late getting back. Your plan stays as it is.",
    },
    "HOURS": {
        "ko": "지금 가면 문을 닫는 곳이 생겨서 바꿀 수 없어요. 원래 일정이 그대로 있어요.",
        "en": "Something would be closed by the time you get there. Your plan stays as it is.",
    },
    "BUDGET": {
        "ko": "남은 교통비 예산 안에서 갈 수 있는 곳이 없어요. 원래 일정이 그대로 있어요.",
        "en": "Nothing fits what's left of your transport budget. Your plan stays as it is.",
    },
    "OTHER": {
        "ko": "지금 바꿀 수 있는 곳을 찾지 못했어요. 원래 일정이 그대로 있어요.",
        "en": "I couldn't find a change that works right now. Your plan stays as it is.",
    },
}
RULES = {"RETURN": "RETURN", "HOURS": "HOURS", "CLOSED": "HOURS", "BUDGET": "BUDGET"}


def say(key: str, lang: str, echo: str = "", **values: object) -> str:
    """echo(있으면) + 준비한 문장."""
    text = TEXT[key]["en" if lang == "en" else "ko"].format(**values)
    return f"{echo} {text}" if echo else text
