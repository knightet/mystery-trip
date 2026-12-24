"""GET /api/v1/regions — 계약 RegionsResponse 모양, 켜짐/꺼짐 기준 (DB·네트워크 없이)."""

from dataclasses import replace

import pytest
import yaml
from fastapi.testclient import TestClient
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from app import config
from app.main import app
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo
from app.routes import get_regions_repo
from app.services.regions import list_regions
from tests.test_contracts import CONTRACTS, OPENAPI_URI, component_validator

pytestmark = pytest.mark.real_regions

DEV = REPO_ROOT / "apps" / "api" / "tests" / "fixtures" / "places_dev.json"
FOOD = "맛집·카페"


@pytest.fixture(autouse=True)
def no_demo_region(monkeypatch):
    monkeypatch.delenv("DEMO_REGION", raising=False)  # .env 값이 섞이지 않게


@pytest.fixture(scope="module")
def registry():
    spec = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text(encoding="utf-8"))
    res = Resource.from_contents(spec, default_specification=DRAFT202012)
    return Registry().with_resource(OPENAPI_URI, res)


def make_repo(counts: dict[str, tuple[int, int]]) -> FakePlaceRepo:
    """지역별 (검증완료 장소 수, 그중 맛집 수)만큼 가짜 장소를 만든다."""
    base = FakePlaceRepo.from_json(DEV).places()[0]
    places = []
    for region, (n, food) in counts.items():
        for i in range(n):
            cats = (FOOD,) if i < food else ("역사·유산",)
            places.append(replace(base, id=f"{region}-{i}", name=f"{region} {i}", region=region,
                                  categories=cats))
    return FakePlaceRepo(places, [], [])


def enough():
    r = config.rules()
    return r["region_min_verified"], r["region_min_food"]


def test_ready_regions_on_others_off():
    v, f = enough()
    repo = make_repo({"대전": (v + 9, f + 9), "공주": (v + 3, f + 1), "논산": (v, f), "금산": (v, f - 1),
                      "부여": (v - 1, f)})
    regions = list_regions(repo)["regions"]
    got = {r["name_ko"]: r["enabled"] for r in regions}
    assert not any(r["enabled"] for r in regions if r.get("start_only"))  # 장소가 많아도 출발·도착만
    assert {name for name, on in got.items() if on} == {"공주", "논산"}
    assert set(got) == set(config.start_regions())


def test_demo_region_pins_enabled(monkeypatch):
    """DEMO_REGION이 있으면 그 지역만 켜져, 배포 서버에 지역 고정이 남았는지 바로 보인다."""
    v, f = enough()
    repo = make_repo({"논산": (v, f), "공주": (v, f), "부여": (v - 1, f)})
    monkeypatch.setenv("DEMO_REGION", "논산")
    assert [r["name_ko"] for r in list_regions(repo)["regions"] if r["enabled"]] == ["논산"]
    monkeypatch.setenv("DEMO_REGION", "공주,부여")  # 부여는 데이터 미달이라 빠진다
    assert [r["name_ko"] for r in list_regions(repo)["regions"] if r["enabled"]] == ["공주"]
    monkeypatch.setenv("DEMO_REGION", "서울")  # 목록에 없는 이름 → 코스 생성도 안 됨
    assert not any(r["enabled"] for r in list_regions(repo)["regions"])


def test_region_without_coords_is_off():
    v, f = enough()
    repo = make_repo({"논산": (v, f), "공주": (v, f)})
    repo._places = [replace(p, lat=None) if p.region == "공주" else p for p in repo._places]
    got = {r["name_ko"]: r["enabled"] for r in list_regions(repo)["regions"]}
    assert got["논산"] and not got["공주"]


def test_all_config_regions_listed_in_order_with_contract_keys(registry):
    body = list_regions(make_repo({}))
    assert [r["code"] for r in body["regions"]] == [r["code"] for r in config.load("regions.json")["regions"]]
    assert all(set(r) - {"start_only"} == {"code", "name_ko", "name_en", "enabled"} for r in body["regions"])
    away = [r for r in body["regions"] if r.get("start_only")]  # 떠나고 돌아올 수만 있다
    assert {"대전", "서울", "세종", "청주"} <= {r["name_ko"] for r in away}
    assert not any(r["enabled"] for r in away)
    assert not list(component_validator(registry, "RegionsResponse").iter_errors(body))


def test_config_disabled_region_stays_off(monkeypatch):
    v, f = enough()
    real_load = config.load
    data = real_load("regions.json")
    off = {**data, "regions": [{**r, "enabled": r["name_ko"] != "공주"} for r in data["regions"]]}
    monkeypatch.setattr(config, "load", lambda name: off if name == "regions.json" else real_load(name))
    got = {r["name_ko"]: r["enabled"] for r in list_regions(make_repo({"공주": (v, f)}))["regions"]}
    assert got["공주"] is False


def test_endpoint_uses_repo(registry):
    v, f = enough()
    app.dependency_overrides[get_regions_repo] = lambda: make_repo({"안동": (v, f)})
    try:
        res = TestClient(app).get("/api/v1/regions")
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200
    assert not list(component_validator(registry, "RegionsResponse").iter_errors(res.json()))
    assert [r["name_ko"] for r in res.json()["regions"] if r["enabled"]] == ["안동"]


def test_endpoint_without_database_uses_dev_data(monkeypatch, registry):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("app.db.load_dotenv", lambda *a, **k: False)  # .env가 있는 PC에서도 DB 없이
    res = TestClient(app).get("/api/v1/regions")
    assert res.status_code == 200
    assert not list(component_validator(registry, "RegionsResponse").iter_errors(res.json()))
