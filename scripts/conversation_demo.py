"""Interactive gateway/host simulation. Run with python -m scripts.conversation_demo."""
import os
from copy import deepcopy
from uuid import uuid4

import httpx
from dotenv import load_dotenv

from scripts.demo import SCHEMA

CATALOGUE = [
    {"id": "profile", "name": "Kê khai hồ sơ Đảng viên", "aliases": ["kê khai đảng viên"],
     "description": "Cập nhật họ tên và ngày sinh trên phiếu nháp hồ sơ."},
    {"id": "meeting", "name": "Đăng ký sinh hoạt thử nghiệm", "aliases": ["đăng ký họp"],
     "description": "Đăng ký chủ đề cho buổi sinh hoạt thử nghiệm."}]

FORMS = {"profile": [{"key": "name", "label": "Họ tên"}, {"key": "dob", "label": "Ngày sinh", "type": "date"}],
         "meeting": [{"key": "topic", "label": "Chủ đề"}]}
OUTPUT = deepcopy(SCHEMA)
OUTPUT["properties"]["actions"]["items"] = {
    "type": "object", "required": ["type", "actionId", "workflowId", "requiresConfirm"],
    "properties": {"type": {"enum": ["open_workflow", "fill_fields", "show_summary"]},
                   "requiresConfirm": {"type": "boolean"}}}


class DemoHost:
    def __init__(self, core):
        self.core = core
        self.session = core.post("/api/v1/init", json={"tenantId": "demo", "conversation": {
            "description": "Hướng dẫn quy trình, điền và xem lại phiếu nháp.",
            "workflows": CATALOGUE}}).raise_for_status().json()["sessionId"]
        self.workflow = None
        self.drafts = {}

    def chat(self, payload):
        context = {}
        if self.workflow:
            draft, values = self.drafts[self.workflow]
            context = {"workflowId": self.workflow, "draftId": draft, "currentValues": values,
                       "missingRequired": [f["key"] for f in FORMS[self.workflow] if not values.get(f["key"])]}
        return self.core.post("/api/v1/chat", json={"sessionId": self.session, "requiredOutputSchema": OUTPUT,
                              "input": {**payload, "context": context}}).raise_for_status().json()["output"]

    def execute(self, action, blocks, approved):
        wid = action["workflowId"]
        result = {k: action[k] for k in ("workflowId", "actionId", "draftId") if k in action}
        result["ok"] = approved
        if approved and action["type"] == "open_workflow":
            self.workflow = wid
            draft, _ = self.drafts.setdefault(wid, (uuid4().hex, {}))
            result.update(draftId=draft, form={"id": wid, "fields": FORMS[wid]})
        elif approved:
            draft, values = self.drafts[self.workflow]
            assert wid == self.workflow and draft == action["draftId"]
            if action["type"] == "fill_fields":
                for block in blocks:
                    if block["type"] == "field_proposal":
                        values.update({i["field_key"]: i["value"] for i in block["items"]})
            else:
                print("Trường | Giá trị đã lưu")
                for field in FORMS[wid]:
                    if field["key"] in values:
                        print(field["label"], "|", values[field["key"]])
                if not values:
                    print("(Phiếu chưa có dữ liệu)")
        return self.chat({"event": "action_result", "result": result})


def run(core):
    host = DemoHost(core)
    while message := input("Bạn (Enter để thoát)> ").strip():
        output = host.chat({"userMessage": message})
        for block in output["blocks"]:
            print(block.get("text") or block.get("items"))
        for action in output["actions"]:
            approved = not action["requiresConfirm"] or input("Xác nhận? [y/N] ").lower() == "y"
            for block in host.execute(action, output["blocks"], approved)["blocks"]:
                print(block["text"])


if __name__ == "__main__":
    load_dotenv(".env")
    with httpx.Client(base_url=os.getenv("GOVBOT_CORE_URL", "http://127.0.0.1:8010"),
                      headers={"Authorization": "Bearer " + os.environ["GOVBOT_SERVICE_KEY"]}, timeout=100) as core:
        run(core)
