import re
from datetime import date, datetime
from typing import TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph

from . import provider
from .contracts import Chat, FormField, Init


class State(TypedDict, total=False):
    session: Init
    chat: Chat
    fields: dict[str, dict]
    focus: list[str]
    proposals: list[dict]
    usage: dict
    readFiles: int
    output: dict


def form_fields(session):
    return index_fields(session.formSchemaSummary.forms[0])


def index_fields(form):
    fields = {}
    for item in form.fields:
        field = FormField(key=item) if isinstance(item, str) else item
        if field.key in fields:
            raise HTTPException(422, "duplicate_field_key")
        fields[field.key] = field.model_dump(exclude_none=True)
    return fields


def grounded(item, field, message):
    if item.evidence not in message or not item.value.strip():
        return False
    if field["type"] == "date":
        try:
            expected = date.fromisoformat(item.value)
        except ValueError:
            return False
        if field.get("notFuture") and expected > date.today():
            return False
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
            try:
                if datetime.strptime(item.evidence.strip(), fmt).date() == expected:
                    return True
            except ValueError:
                continue
        return False
    return (field["type"] in {"text", "textarea", "select", "radio", "email", "tel"}
            and item.value in item.evidence
            and field["minLen"] <= len(item.value) <= field.get("maxLength", 4000)
            and (not field.get("pattern") or re.fullmatch(field["pattern"], item.value) is not None)
            and ("options" not in field or item.value in field["options"]))


def build_graph(client):
    async def extract_fields(state):
        turn = state["chat"].input
        text = turn.userMessage or ""
        message, files, usage = text, [], {"inputTokens": 0, "outputTokens": 0}
        for attachment in turn.attachments:
            transcript, tokens = await provider.read_file(client, attachment)
            for key in usage:
                usage[key] += tokens[key]
            transcript = transcript.replace("[END FILE]", "").replace("[FILE", "(FILE")
            if transcript.strip():
                files.append((attachment.kind, transcript))
                message += "\n\n[FILE %s]\n%s\n[END FILE]" % (attachment.name or attachment.kind, transcript)
        state_update = {"usage": usage, "readFiles": len(files)}
        if not message.strip():
            return {"proposals": [], **state_update}
        items, tokens = await provider.extract(client, message.strip(), state["fields"],
                                               state["focus"], state["session"])
        for key in usage:
            usage[key] += tokens[key]
        proposed = {}
        for item in items:
            field = state["fields"].get(item.field_key)
            if not field or not grounded(item, field, message):
                continue
            if item.evidence in text:
                source = "text"
            else:
                source = next((kind for kind, body in files if item.evidence in body), "text")
            proposed[item.field_key] = (item.value, source)
        proposals = [{"field_key": key, "value": value, "source": source}
                     for key, (value, source) in proposed.items()
                     if turn.context.currentValues.get(key) != value]
        return {"proposals": proposals, **state_update}

    def compose(state):
        turn = state["chat"].input
        allowed = state["session"].outputCatalogue
        blocks, actions, focus = [], [], []

        def say(kind, message):
            block = kind if kind in allowed else "text"
            if block not in allowed:
                raise HTTPException(422, "unsupported_output_catalogue")
            blocks.append({"type": block, "text": message})

        proposals = state.get("proposals", [])
        if proposals and "field_proposal" in allowed:
            blocks.append({"type": "field_proposal", "items": proposals})
            say("confirm", "Đồng chí có muốn điền các giá trị vừa đề xuất vào phiếu nháp?")
            actions.append({"type": "fill_fields", "requiresConfirm": True})
        else:
            if turn.result and not turn.result.ok:
                labels = [state["fields"][k].get("label") or k for k in turn.result.fieldErrors
                          if k in state["fields"]]
                say("text", "Ứng dụng báo lỗi. Vui lòng kiểm tra " +
                    (", ".join(labels) or "phiếu nháp") + ".")
            elif turn.result:
                say("text", "Ứng dụng đã xác nhận điền thông tin.")
            focus = [k for k in turn.context.missingRequired if k in state["fields"]][:3]
            if focus:
                labels = [state["fields"][k].get("label") or k for k in focus]
                say("question", "Đồng chí vui lòng cung cấp " + ", ".join(labels) + ".")
            elif turn.attachments and not state.get("readFiles"):
                say("text", "Tôi chưa đọc được nội dung nào từ ảnh hoặc tệp này. Đồng chí thử ảnh rõ hơn hoặc nhập bằng chữ giúp tôi nhé.")
            else:
                say("text", "Đồng chí có thể xem lại phiếu hoặc cho biết thông tin cần cập nhật.")
        return {"output": {"blocks": blocks, "actions": actions}, "focus": focus}

    graph = StateGraph(State)
    graph.add_node("extract", extract_fields)
    graph.add_node("compose", compose)
    graph.add_conditional_edges(START, lambda s: "compose" if s["chat"].input.event else "extract",
                                {"compose": "compose", "extract": "extract"})
    graph.add_edge("extract", "compose")
    graph.add_edge("compose", END)
    return graph.compile()
