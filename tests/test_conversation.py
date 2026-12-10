import json

import httpx
from fastapi.testclient import TestClient

from govbot.app import create_app
from scripts.conversation_demo import DemoHost, OUTPUT


def test_conversation(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GOVBOT_SERVICE_KEY", "test")
    monkeypatch.setenv("GOVBOT_LLM_API_KEY", "test")
    intents = {"hướng dẫn": ("answer", None), "hai lựa chọn": ("clarify", None),
               "mở phiếu": ("open", "profile"), "mở họp": ("open", "meeting"),
               "mở lạ": ("open", "invalid"), "An": ("fill", None), "xem lại": ("summary", None)}

    def infer(request):
        messages = json.loads(request.content)["messages"]
        if "Extract only" in messages[0]["content"]:
            body = {"items": [{"field_key": "name", "value": "An", "evidence": "An"}]}
        else:
            intent, wid = intents[messages[-1]["content"]]
            body = {"intent": intent, "workflowId": wid, "reply": "Hướng dẫn theo danh mục."}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]})

    with TestClient(create_app(str(tmp_path / "db"), httpx.MockTransport(infer)),
                    headers={"Authorization": "Bearer test"}) as core:
        host = DemoHost(core)

        def chat(text):
            return host.chat({"userMessage": text})

        def execute(output, approve=True):
            return host.execute(output["actions"][0], output["blocks"], approve)

        for message in ("hướng dẫn", "hai lựa chọn", "mở lạ", "xem lại"):
            assert chat(message)["actions"] == []
        assert "Họ tên" in execute(chat("mở phiếu"))["blocks"][-1]["text"]
        proposal = chat("An")
        assert proposal["actions"][0]["requiresConfirm"]
        execute(proposal, False)
        execute(chat("xem lại"))
        assert "Họ tên | An" not in capsys.readouterr().out
        assert not chat("hướng dẫn")["actions"]
        execute(chat("An"))
        execute(chat("xem lại"))
        assert "Họ tên | An" in capsys.readouterr().out
        switch = chat("mở họp")
        assert switch["actions"][0]["requiresConfirm"]
        execute(switch, False)
        assert host.workflow == "profile"
        assert "Chủ đề" in execute(chat("mở họp"))["blocks"][-1]["text"]
        stale = core.post("/api/v1/chat", json={"sessionId": host.session, "requiredOutputSchema": OUTPUT,
            "input": {"event": "action_result", "context": {},
                      "result": {"ok": False, **proposal["actions"][0]}}})
        assert stale.status_code == 409


def test_a_photo_with_a_form_open_goes_straight_to_extraction(tmp_path, monkeypatch):
    import base64

    monkeypatch.setenv("GOVBOT_SERVICE_KEY", "test")
    monkeypatch.setenv("GOVBOT_LLM_API_KEY", "test")
    png = base64.b64encode(bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]) + b"0" * 32).decode()
    seen = []

    def infer(request):
        system = json.loads(request.content)["messages"][0]["content"]
        seen.append(system[:12])
        if system.startswith("Transcribe"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "Họ tên: An"}}]})
        if system.startswith("Extract only"):
            body = {"items": [{"field_key": "name", "value": "An", "evidence": "An"}]}
        else:
            body = {"intent": "open", "workflowId": "profile"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]})

    with TestClient(create_app(str(tmp_path / "db"), httpx.MockTransport(infer)),
                    headers={"Authorization": "Bearer test"}) as core:
        host = DemoHost(core)
        no_form = host.chat({"attachments": [{"kind": "image", "mime": "image/png", "name": "a.png", "data": png}]})
        assert "mở phiếu" in no_form["blocks"][0]["text"] and seen == []              # nothing was sent to a model
        opened = host.chat({"userMessage": "mở phiếu"})
        host.execute(opened["actions"][0], opened["blocks"], True)
        seen.clear()
        reply = host.chat({"attachments": [{"kind": "image", "mime": "image/png", "name": "a.png", "data": png}]})
        assert seen == ["Transcribe t", "Extract only"]                              # no intent call
        assert reply["blocks"][0]["items"] == [{"field_key": "name", "value": "An", "source": "image"}]
        assert reply["actions"][0]["type"] == "fill_fields"
