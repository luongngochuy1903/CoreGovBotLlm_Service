"""Conversation turns for catalogue-backed sessions."""
from uuid import uuid4

from fastapi import HTTPException

from . import provider
from .contracts import Decision
from .workflow import index_fields


async def converse(client, graph, session, chat, memory, focus):
    turn = chat.input
    context = turn.context
    catalogue = {w.id: w for w in session.conversation.workflows}
    active = memory.get("active", {})
    fields = active.get("fields", {})
    pending = memory.get("pending", {})
    blocks, actions = [], []
    usage = {"inputTokens": 0, "outputTokens": 0}

    def say(message, kind="text"):
        if kind not in session.outputCatalogue:
            kind = "text"
        if kind not in session.outputCatalogue:
            raise HTTPException(422, "unsupported_output_catalogue")
        blocks.append({"type": kind, "text": message})

    def action(kind, workflow, draft=None, confirm=False):
        if pending:
            raise HTTPException(409, "previous_action_pending")
        item = {"type": kind, "actionId": uuid4().hex, "workflowId": workflow,
                "requiresConfirm": confirm}
        if draft:
            item["draftId"] = draft
        memory["pending"] = item
        actions.append(item)

    def check_context(record):
        if (context.workflowId, context.draftId) != (record["workflowId"], record["draftId"]):
            raise HTTPException(409, "draft_context_mismatch")

    def ask_next():
        keys = [k for k in context.missingRequired if k in fields][:3]
        if keys:
            labels = [fields[k].get("label") or k for k in keys]
            say("Đồng chí vui lòng cung cấp " + ", ".join(labels) + ".", "question")
        else:
            say("Đồng chí có thể yêu cầu xem lại phiếu hoặc cập nhật thông tin.")
        return keys

    if turn.event:
        result = turn.result
        if (not pending or result.actionId != pending["actionId"]
                or result.workflowId != pending["workflowId"]
                or ("draftId" in pending and result.draftId != pending["draftId"])):
            raise HTTPException(409, "unexpected_action_result")
        kind = pending["type"]
        del memory["pending"]
        if not result.ok:
            labels = [fields[k].get("label") or k for k in result.fieldErrors if k in fields]
            say("Thao tác chưa hoàn tất." + (" Vui lòng kiểm tra " + ", ".join(labels) + "." if labels else ""))
        elif kind == "open_workflow":
            if not result.form or not result.draftId:
                raise HTTPException(422, "missing_open_result")
            fields = index_fields(result.form)
            active = {"workflowId": result.workflowId, "draftId": result.draftId, "fields": fields}
            check_context(active)
            memory["active"] = active
            say("Đã mở phiếu " + catalogue[result.workflowId].name + ".")
            focus = ask_next()
        else:
            check_context(active)
            if kind == "fill_fields":
                say("Ứng dụng đã xác nhận điền thông tin.")
                focus = ask_next()
            else:
                say("Ứng dụng đã hiển thị phần tổng hợp của phiếu.")
    else:
        if active:
            check_context(active)
        if turn.attachments and active:
            # a photo or PDF sent while a form is open is form data: no need to ask which intent it is
            decision = Decision(intent="fill")
        elif turn.attachments and not (turn.userMessage or "").strip():
            decision = Decision(intent="answer", reply="Đồng chí hãy mở phiếu cần kê khai trước khi gửi ảnh hoặc tệp.")
        else:
            decision, usage = await provider.decide(client, turn.userMessage, {
                **session.conversation.model_dump(), "locale": session.locale, "rules": session.rules,
                "activeWorkflowId": active.get("workflowId"), "fields": fields,
                "lastQuestionFields": focus, "previousReply": memory.get("discussion")})
        if decision.intent == "open" and decision.workflowId in catalogue:
            if decision.workflowId == active.get("workflowId"):
                say("Đồng chí đang điền phiếu này.")
                focus = ask_next()
            else:
                name = catalogue[decision.workflowId].name
                say(("Đồng chí muốn chuyển sang " + name + "?") if active else ("Đang yêu cầu mở " + name + "."))
                action("open_workflow", decision.workflowId, confirm=bool(active))
        elif decision.intent == "summary" and active:
            say("Đang yêu cầu tổng hợp thông tin đã lưu.")
            action("show_summary", active["workflowId"], active["draftId"])
        elif decision.intent == "summary":
            say("Đồng chí chưa mở phiếu. Đồng chí muốn thực hiện quy trình nào?")
        elif decision.intent == "fill" and active:
            state = await graph.ainvoke({"session": session, "chat": chat, "fields": fields, "focus": focus})
            blocks.extend(state["output"]["blocks"])
            focus = state["focus"]
            usage = {k: usage[k] + state["usage"][k] for k in usage}
            if state["output"]["actions"]:
                action("fill_fields", active["workflowId"], active["draftId"], confirm=True)
        elif decision.intent in ("answer", "clarify") and decision.reply:
            say(decision.reply)
            memory["discussion"] = decision.reply
        else:
            names = ", ".join(w.name for w in catalogue.values())
            say("Đồng chí muốn chọn quy trình nào? " + names if names else "Hiện chưa có quy trình khả dụng.")
    return {"output": {"blocks": blocks, "actions": actions}, "focus": focus, "usage": usage}
