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
