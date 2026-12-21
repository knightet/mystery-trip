"""B10: 모든 오류가 계약 Error 모양으로 나가는지, 요청 id와 로그에 남기지 말아야 할 값.

없는 주소(404), 안 되는 메서드(405), 요청 모양 오류(422), 깨진 JSON, 처리 못 한 예외(500),
ApiError(404·409), 느린 응답(코스 생성 504는 test_generate에서) 모두 code·message_ko·message_en·request_id.
"""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import REQUEST_ID_HEADER, install_error_handlers
from app.main import app
from app.repo import FakePlaceRepo
from app.repo.trips import MemoryTripRepo
from app.routes import get_trip_deps
from app.services.generate import MemoryGenerationStore
from app.services.trips import TripDeps
from tests.test_contracts import component_validator, errors_of, openapi, registry  # noqa: F401
from tests.test_generate import FIX


@pytest.fixture
def client():
    trips = TripDeps(trips=MemoryTripRepo(MemoryGenerationStore()), places=FakePlaceRepo.from_json(FIX),
                     tags_fn=None)
    app.dependency_overrides[get_trip_deps] = lambda: trips
    yield TestClient(app)
    app.dependency_overrides.clear()


def check_error(registry, res, status: int, code: str) -> dict:  # noqa: F811
    assert res.status_code == status, res.text
    body = res.json()
    assert errors_of(component_validator(registry, "Error"), body) == []
    assert body["code"] == code
    assert body["message_ko"] and body["message_en"]
    assert body["request_id"] == res.headers[REQUEST_ID_HEADER]
    return body


def test_unknown_path_is_error_shape(client, registry):  # noqa: F811
    for path in ("/api/v1/nope", "/nope", "/api/v2/regions"):
        body = check_error(registry, client.get(path), 404, "NOT_FOUND")
        assert "detail" not in body


def test_wrong_method_is_error_shape(client, registry):  # noqa: F811
    res = client.get("/api/v1/courses/generate")
    check_error(registry, res, 405, "METHOD_NOT_ALLOWED")
    assert "POST" in res.headers["allow"]
    check_error(registry, client.delete("/api/v1/trips/ABCD2345"), 405, "METHOD_NOT_ALLOWED")


def test_bad_body_is_error_shape(client, registry):  # noqa: F811
    check_error(registry, client.post("/api/v1/trips", json={}), 422, "VALIDATION_ERROR")
    check_error(registry, client.post("/api/v1/trips", json={"generation_id": "x", "plan_index": 0,
                                                             "reveal_mode": "FULL", "extra": 1}),
                422, "VALIDATION_ERROR")
    bad_json = client.post("/api/v1/courses/generate", content=b"{not json",
                           headers={"content-type": "application/json"})
    check_error(registry, bad_json, 422, "VALIDATION_ERROR")
    check_error(registry, client.post("/api/v1/trips/ABCD2345/steps/x/arrive"), 422, "VALIDATION_ERROR")


def test_api_errors_keep_their_status(client, registry):  # noqa: F811
    check_error(registry, client.get("/api/v1/trips/ABCD2345"), 404, "TRIP_NOT_FOUND")
    check_error(registry, client.get("/api/v1/trips/ABCD2345/summary"), 404, "TRIP_NOT_FOUND")


def test_unhandled_exception_is_500_error_shape(registry, caplog):  # noqa: F811
    demo = FastAPI()
    install_error_handlers(demo)

    @demo.get("/boom")
    def boom():
        raise RuntimeError("secret-value-36.3501,127.3848")

    with caplog.at_level(logging.INFO, logger="app.errors"):
        res = TestClient(demo).get("/boom")
    check_error(registry, res, 500, "INTERNAL_ERROR")
    assert "RuntimeError at tests/test_errors.py" in caplog.text
    assert "secret-value" not in caplog.text and "36.3501" not in caplog.text


def test_request_id_header_on_success_and_client_id(client):
    ok = client.get("/health")
    assert ok.headers[REQUEST_ID_HEADER].startswith("req_")
    mine = client.get("/api/v1/nope", headers={REQUEST_ID_HEADER: "app-1234abcd"})
    assert mine.headers[REQUEST_ID_HEADER] == "app-1234abcd" == mine.json()["request_id"]
    weird = client.get("/api/v1/nope", headers={REQUEST_ID_HEADER: "a b<script>"})
    assert weird.json()["request_id"].startswith("req_")


def test_logs_have_no_trip_code_or_location(client, caplog):
    with caplog.at_level(logging.INFO, logger="app"):
        res = client.post("/api/v1/trips/zxcv2345/steps/1/arrive",
                          json={"method": "GEO", "lat": 36.32719, "lng": 127.42701})
        client.get("/api/v1/trips/ZXCV2345")
    assert res.json()["code"] == "TRIP_NOT_FOUND"
    text = caplog.text
    assert "ZXCV2345" not in text.upper()
    assert "36.32719" not in text and "127.42701" not in text
    assert "trip#" in text
    assert "/api/v1/trips/{code}/steps/{seq}/arrive" in text  # 경로 틀만
    assert "POST /api/v1/trips/zxcv" not in text


def test_uvicorn_access_log_is_off():
    assert logging.getLogger("uvicorn.access").disabled
