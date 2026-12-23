"""태그 재료에서 조사 메모 빼기 (step_content.tag_material)."""

from types import SimpleNamespace

import pytest

from app.services.step_content import tag_material


def material(text, *sub_tags):
    return tag_material(SimpleNamespace(tag_material=text, sub_tags=list(sub_tags)))


@pytest.mark.parametrize("text, want", [
    ("관리사무소 041-753-3219 · 수삼센터 단독 영업시간·인삼튀김 가격은 못 찾음", "시장"),
    ("대표 메뉴 특전복삼계탕 · 가격 못 찾음 (041-752-2678)", "대표 메뉴 특전복삼계탕 | 시장"),
    ("공주국밥 12,000원, 하얀국밥 11,000원", "공주국밥 | 하얀국밥 | 시장"),
    ("대표 복탕. 가격(비공식): 냉동복탕 16,000원, 우어회 소 45,000원/대 55,000원. "
     "전화 041-745-1836 로 확인 필요",
     "대표 복탕 | 우어회 | 시장"),
    ("12월 관측실 회차 14:25·15:25·16:25 (각 25분), 천체투영관 15·16·17시", "관측실 | 천체투영관 | 시장"),
    ("기본 1시간 무료, 초과 시 30분당 500원. '타슈' 앱으로 QR 스캔. 만 15세 이상만 이용", "시장"),
    ("겨울 전시 '겨울, 마음 조각집'(~2027-01-31). 세종시민 50% 할인", "겨울 전시 '겨울, 마음 조각집' | 시장"),
    ("무령왕 금제관식 전시 · 상설 무료(기획전은 유료일 수 있음)", "무령왕 금제관식 전시 | 시장"),
    ("오층석탑 (퀴즈: 몇 층? → 5층)", "오층석탑 | 시장"),  # 퀴즈 답이 태그로 나가면 안 된다
])
def test_memo_is_removed_and_sub_tags_fill(text, want):
    assert material(text, "시장") == want


@pytest.mark.parametrize("text", [
    "성벽 길이 2,660m · 금강이 내려다보이는 성",
    "진잠(원내동) 동네의 얼큰한 칼국수집",
    "청주 성안길 건물 3층의 방탈출 카페",
    "전통시장 구경 · 시원한 강바람 · 공원 산책",  # '시', '원', '공' 글자만으로 빼지 않는다
])
def test_features_stay_as_written(text):
    assert material(text, "시장") == text


def test_nothing_left():
    assert material("가격 못 찾음") is None
    assert material(None) is None
    assert material("  ", "노포", " ") == "노포"
