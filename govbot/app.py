import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable

from .conversation import converse
from .contracts import Chat, Init
from .workflow import build_graph, form_fields


def create_app(db_path=None, transport=None):
    @asynccontextmanager
    async def lifespan(app):
        load_dotenv(".env")
        path = db_path or os.getenv("GOVBOT_SESSION_DB", "govbot.sqlite3")
        app.state.key = os.getenv("GOVBOT_SERVICE_KEY")
        if not app.state.key:
            raise RuntimeError("Set GOVBOT_SERVICE_KEY before starting GovBot")
        app.state.db_path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, config TEXT NOT NULL, focus TEXT NOT NULL,
                version INTEGER NOT NULL, expires INTEGER NOT NULL)""")
            if "conversation" not in {r[1] for r in db.execute("PRAGMA table_info(sessions)")}:
                db.execute("ALTER TABLE sessions ADD COLUMN conversation TEXT NOT NULL DEFAULT '{}'")
        async with httpx.AsyncClient(transport=transport, timeout=45) as client:
            app.state.client = client
            app.state.graph = build_graph(client)
            yield

    app = FastAPI(title="GovBot Core", version="0.1.0", lifespan=lifespan)

    def authorize(request: Request, authorization: str = Header(default="")):
        expected = "Bearer " + request.app.state.key
        if not secrets.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, "invalid_service_key")

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse(status_code=422, content={"detail": "invalid_request",
                            "fields": [e["loc"] for e in error.errors()]})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/v1/init", dependencies=[Depends(authorize)])
    def init(session: Init):
        if session.formSchemaSummary:
            form_fields(session)
        sid = secrets.token_urlsafe(32)
        now = int(time.time())
        with closing(sqlite3.connect(app.state.db_path)) as db, db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            db.execute("INSERT INTO sessions (id,config,focus,version,expires) VALUES (?,?,?,0,?)",
                       (sid, session.model_dump_json(), "[]", now + 86400))
        return {"sessionId": sid, "ruleVersion": "1"}

    @app.post("/api/v1/chat", dependencies=[Depends(authorize)])
    async def chat(body: Chat):
        with closing(sqlite3.connect(app.state.db_path)) as db:
            row = db.execute("SELECT config,focus,version,conversation FROM sessions WHERE id=? AND expires>?",
                             (body.sessionId, int(time.time()))).fetchone()
        if not row:
            raise HTTPException(404, "session_expired_or_unknown")
        try:
            Draft202012Validator.check_schema(body.requiredOutputSchema)
            validator = Draft202012Validator(body.requiredOutputSchema, registry=Registry())
        except SchemaError:
            raise HTTPException(422, "invalid_output_schema") from None
        session = Init.model_validate_json(row[0])
        memory = json.loads(row[3])
        if session.conversation:
            state = await converse(app.state.client, app.state.graph, session, body, memory, json.loads(row[1]))
        else:
            state = await app.state.graph.ainvoke({"session": session, "chat": body,
                    "fields": form_fields(session), "focus": json.loads(row[1])})
        output = state["output"]
        # Gateways may require a blocks-only envelope. Only omit empty actions.
        try:
            if not output["actions"] and not validator.is_valid(output):
                output = {"blocks": output["blocks"]}
            if not validator.is_valid(output):
                raise HTTPException(422, "incompatible_output_schema")
        except (Unresolvable, RecursionError):
            raise HTTPException(422, "unresolvable_output_schema") from None
        with closing(sqlite3.connect(app.state.db_path)) as db, db:
            updated = db.execute("UPDATE sessions SET focus=?,conversation=?,version=version+1 WHERE id=? AND version=? AND expires>?",
                                 (json.dumps(state["focus"]), json.dumps(memory), body.sessionId, row[2], int(time.time())))
            if not updated.rowcount:
                raise HTTPException(409, "session_changed_refresh_context")
        return {"output": output, "usage": state.get("usage", {"inputTokens": 0, "outputTokens": 0})}

    return app


app = create_app()
