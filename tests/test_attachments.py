import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from govbot.app import create_app
from scripts.demo import SCHEMA

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()
BLANK = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"B" * 32).decode()
PDF = base64.b64encode(b"%PDF-1.4 " + b"0" * 32).decode()
CARD = "Họ tên: Lê Thiên Bảo\nNgày sinh: 12/03/1985"


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("GOVBOT_SERVICE_KEY", "k")
    monkeypatch.setenv("GOVBOT_LLM_API_KEY", "inference")
    monkeypatch.setenv("GOVBOT_LLM_MODEL", "example")
    calls = []

    def inference(request):
        body = json.loads(request.content)
        calls.append(body)
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        if "Transcribe" in system:
            text = "" if BLANK in json.dumps(user) else CARD
            return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                             "usage": {"prompt_tokens": 7, "completion_tokens": 3}})
        items = []
        if "Lê Thiên Bảo" in user:
            items = [{"field_key": "full_name", "value": "Lê Thiên Bảo", "evidence": "Lê Thiên Bảo"},
                     {"field_key": "dob", "value": "1985-03-12", "evidence": "12/03/1985"}]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"items": items})}}],
                                         "usage": {"prompt_tokens": 20, "completion_tokens": 10}})

    app = create_app(str(tmp_path / "c.sqlite3"), httpx.MockTransport(inference))
    with TestClient(app, headers={"Authorization": "Bearer k"}) as client:
        sid = client.post("/api/v1/init", json={"tenantId": "t", "formSchemaSummary": {"forms": [
            {"id": "p", "fields": ["full_name", {"key": "dob", "type": "date"}]}]}}).json()["sessionId"]
        yield client, sid, calls


def chat(client, sid, attachments, message=None):
    turn = {"attachments": attachments, "context": {}}
    if message:
        turn["userMessage"] = message
    return client.post("/api/v1/chat", json={"sessionId": sid, "requiredOutputSchema": SCHEMA, "input": turn})


def image(data=PNG, name="card.png"):
    return {"kind": "image", "mime": "image/png", "name": name, "data": data}


def test_image_only_turn_extracts_from_file(core):
    client, sid, calls = core
    reply = chat(client, sid, [image()])
    assert reply.status_code == 200
    items = reply.json()["output"]["blocks"][0]["items"]
    assert {i["field_key"]: (i["value"], i["source"]) for i in items} == {
        "full_name": ("Lê Thiên Bảo", "image"), "dob": ("1985-03-12", "image")}
    assert reply.json()["usage"] == {"inputTokens": 27, "outputTokens": 13}
    part = calls[0]["messages"][-1]["content"][0]
    assert part["type"] == "image_url" and part["image_url"]["url"] == "data:image/png;base64," + PNG
    assert "[FILE card.png]" in calls[1]["messages"][-1]["content"]


def test_pdf_goes_as_file_part_and_text_keeps_its_own_source(core):
    client, sid, calls = core
    reply = chat(client, sid, [{"kind": "file", "mime": "application/pdf", "name": "a.pdf", "data": PDF}],
                 "Tôi tên là Lê Thiên Bảo")
    items = {i["field_key"]: i["source"] for i in reply.json()["output"]["blocks"][0]["items"]}
    assert items == {"full_name": "text", "dob": "file"}
    assert calls[0]["messages"][-1]["content"][0]["type"] == "file"


def test_unreadable_file_gets_own_message(core):
    client, sid, _ = core
    reply = chat(client, sid, [image(BLANK, "blank.png")])
    block = reply.json()["output"]["blocks"][0]
    assert block["type"] == "text" and "chưa đọc được" in block["text"]


def test_transcript_cannot_forge_markers(core, monkeypatch):
    client, sid, calls = core
    chat(client, sid, [image()])
    assert calls[1]["messages"][-1]["content"].count("[END FILE]") == 1


@pytest.mark.parametrize("attachments", [
    [image(data="not base64!")],
    [{"kind": "image", "mime": "image/gif", "name": "x", "data": PNG}],
    [{"kind": "file", "mime": "image/png", "name": "x", "data": PNG}],
    [image()] * 6,
])
def test_bad_attachments_rejected(core, attachments):
    client, sid, calls = core
    assert chat(client, sid, attachments).status_code == 422
    assert calls == []


def test_turn_needs_text_or_file(core):
    client, sid, _ = core
    assert chat(client, sid, []).status_code == 422
