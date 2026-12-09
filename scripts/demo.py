"""Run the text workflow against GovBot Core and a disposable MockApp database."""
import argparse
import json
import os

import httpx
from dotenv import load_dotenv

MESSAGE = "Căn cước công dân. Số/ No.:079205016117. Họ và tên / Full name: là Lê Thiên Bảo. Ngày sinh / Date of birth: 05/12/2005. Giới tính / Sex: Nam. Số điện thoại: 0967050519"
EXPECTED = {"full_name": "Nguyễn Minh An", "dob": "1985-03-12", "gender": "Nam", "cccd": "079205016117"}
SCHEMA = {
    "type": "object", "required": ["blocks", "actions"], "additionalProperties": False,
    "properties": {
        "blocks": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["type"], "properties": {
                "type": {"enum": ["text", "question", "field_proposal", "confirm"]}}}},
        "actions": {"type": "array", "items": {
            "type": "object", "required": ["type", "requiresConfirm"],
            "properties": {"type": {"const": "fill_fields"}, "requiresConfirm": {"const": True}}}},
    },
}


def run(host, core, confirm=input):
    host.post("/api/auth/login", json={"username": "moi", "password": "123456"}).raise_for_status()
    schema = host.get("/api/form-schema").raise_for_status().json()
    fields = [f for step in schema["steps"] if step["id"] == "basic"
              for group in step["groups"] for f in group["f"] if f["key"] in (*EXPECTED, "phone")]
    official = host.get("/api/official").raise_for_status().json()["data"]
    drafts = host.get("/api/updates").raise_for_status().json()
    draft = next((d for d in drafts if d["status"] in ("draft", "rejected", "pending")), None)
    if draft and draft["status"] == "pending":
        raise RuntimeError("Phiếu demo đang chờ phê duyệt. Hãy chạy với database demo mới.")
    data = draft["data"] if draft else official

    session = core.post("/api/v1/init", json={"tenantId": "mockapp",
        "formSchemaSummary": {"forms": [{"id": "profile", "fields": fields}]}}).raise_for_status().json()

    def chat(payload, values):
        context = {"screen": "form.step1", "currentValues": {f["key"]: values.get(f["key"]) for f in fields},
                   "missingRequired": [f["key"] for f in fields if not values.get(f["key"])]}
        response = core.post("/api/v1/chat", json={"sessionId": session["sessionId"],
            "input": {**payload, "context": context}, "requiredOutputSchema": SCHEMA})
        output = response.raise_for_status().json()["output"]
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return output

    output = chat({"userMessage": MESSAGE}, data)
    patch = {i["field_key"]: i["value"] for b in output["blocks"] if b["type"] == "field_proposal"
             for i in b["items"]}
    expected = {k: v for k, v in EXPECTED.items() if data.get(k) != v}
    if patch != expected:
        raise RuntimeError("Kết quả trích xuất khác dữ liệu mẫu. Dừng trước khi ghi.")
    if not patch or confirm("Ghi đề xuất vào phiếu NHÁP của tài khoản demo? [y/N] ").lower() != "y":
        return
    if not draft:
        draft = host.post("/api/updates").raise_for_status().json()
    result = host.patch(f"/api/updates/{draft['id']}", json={"data": patch}).raise_for_status().json()
    chat({"event": "action_result", "result": {"ok": not result["errors"], "fieldErrors": result["errors"]}},
         result["data"])
    return draft["id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", default="http://127.0.0.1:8010")
    parser.add_argument("--host", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    load_dotenv(".env")
    headers = {"Authorization": "Bearer " + os.environ["GOVBOT_SERVICE_KEY"]}
    with httpx.Client(base_url=args.host) as host, httpx.Client(base_url=args.core, headers=headers, timeout=60) as core:
        run(host, core)
