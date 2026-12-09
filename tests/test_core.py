import json

import httpx
import pytest
from fastapi.testclient import TestClient

from govbot.app import create_app
from scripts.demo import SCHEMA

MESSAGE = "Tôi tên là Lê Thiên Bảo, sinh ngày 12/03/1985."
EXPECTED = {"full_name": "Lê Thiên Bảo", "dob": "1985-03-12"}


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("GOVBOT_SERVICE_KEY", "test-key")
    monkeypatch.setenv("GOVBOT_LLM_MODEL", "example")
    monkeypatch.setenv("GOVBOT_LLM_API_KEY", "inference-key")
    requests = []

    def inference(request):
        assert request.headers["authorization"] == "Bearer inference-key"
        body = json.loads(request.content)
        requests.append(body)
        message = body["messages"][-1]["content"]
        if message == "timeout":
            raise httpx.ReadTimeout("test")
        items = []
        if message == MESSAGE:
            items = [{"field_key": k, "value": v, "evidence": "12/03/1985" if k == "dob" else v}
                     for k, v in EXPECTED.items()]
            items += [{"field_key": "phone", "value": "0900123456", "evidence": "0900123456"},
                      {"field_key": "secret", "value": "An", "evidence": "An"}]
        content = "invalid" if message == "invalid" else json.dumps({"items": items})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                         "usage": {"prompt_tokens": 20, "completion_tokens": 10}})

    path = str(tmp_path / "core.sqlite3")

    def client():
        return TestClient(create_app(path, httpx.MockTransport(inference)),
                          headers={"Authorization": "Bearer test-key"})

    return client, requests


def init(core):
    response = core.post("/api/v1/init", json={"tenantId": "mockapp", "formSchemaSummary": {
        "forms": [{"id": "profile", "fields": ["full_name", {"key": "dob", "type": "date"}, "phone"]}]}})
    assert response.status_code == 200
    return response.json()["sessionId"]


def send(core, sid, message=MESSAGE, schema=SCHEMA):
    return core.post("/api/v1/chat", json={"sessionId": sid, "requiredOutputSchema": schema,
        "input": {"userMessage": message, "context": {"missingRequired": ["full_name"]}}})


def test_session_restart_and_extraction(service):
    client, requests = service
    with client() as core:
        sid = init(core)
        assert send(core, sid, "Tôi muốn kê khai").json()["output"]["blocks"][0]["type"] == "question"
    with client() as core:
        reply = send(core, sid).json()
        items = reply["output"]["blocks"][0]["items"]
        assert {i["field_key"]: i["value"] for i in items} == EXPECTED
        assert reply["output"]["actions"] == [{"type": "fill_fields", "requiresConfirm": True}]
        assert reply["usage"]["inputTokens"] == 20
        assert '"lastQuestionFields": ["full_name"]' in requests[-1]["messages"][0]["content"]


def test_errors(service):
    client, _ = service
    with client() as core:
        sid = init(core)
        assert send(core, sid, schema={"type": "array"}).status_code == 422
        assert send(core, sid, schema={"$ref": "https://example.org/schema"}).status_code == 422
        assert send(core, sid, "timeout").status_code == 504
        assert send(core, sid, "invalid").status_code == 502
        assert send(core, "unknown").status_code == 404
        core.headers.pop("authorization")
        assert send(core, sid).status_code == 401


def test_mockapp_draft(service, tmp_path, monkeypatch):
    """Optional workspace integration with the sibling MockApp and its dependencies."""
    from pathlib import Path
    from scripts import demo

    monkeypatch.setattr(demo, "MESSAGE", MESSAGE)
    monkeypatch.setattr(demo, "EXPECTED", EXPECTED)

    host_dir = Path(__file__).resolve().parents[2] / "MockAppForGovBot_Service"
    if not host_dir.exists():
        pytest.skip("MockApp checkout required")
    pytest.importorskip("sqlmodel")
    pytest.importorskip("segno")
    monkeypatch.setenv("APP_DB_URL", f"sqlite:///{tmp_path / 'host.sqlite3'}")
    monkeypatch.syspath_prepend(str(host_dir))
    from backend.main import app

    client, requests = service
    with TestClient(app) as host, client() as core:
        uid = demo.run(host, core, confirm=lambda _: "y")
        draft = host.get(f"/api/updates/{uid}").raise_for_status().json()
        assert draft["status"] == "draft"
        assert {k: draft["data"][k] for k in EXPECTED} == EXPECTED
        assert len(requests) == 1
