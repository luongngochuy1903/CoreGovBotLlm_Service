import base64
import binascii
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Key = Annotated[str, Field(min_length=1, max_length=128)]
Text = Annotated[str, Field(min_length=1, max_length=4000)]


class FormField(BaseModel):
    key: Key
    label: str = ""
    type: str = "text"
    options: list[str] | None = None
    maxLength: int | None = Field(default=None, ge=1)
    minLen: int = Field(default=1, ge=0)
    pattern: str | None = None
    notFuture: bool = False

    @model_validator(mode="after")
    def valid_pattern(self):
        if self.pattern:
            try:
                re.compile(self.pattern)
            except re.error as exc:
                raise ValueError("invalid field pattern") from exc
        return self


class Form(BaseModel):
    id: Key
    fields: list[FormField | Key] = Field(min_length=1, max_length=500)


class Summary(BaseModel):
    forms: list[Form] = Field(min_length=1, max_length=1)


class Workflow(BaseModel):
    id: Key
    name: Text
    aliases: list[Key] = Field(default_factory=list)
    description: Text


class Conversation(BaseModel):
    description: Text
    workflows: list[Workflow] = Field(max_length=500)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({w.id for w in self.workflows}) != len(self.workflows):
            raise ValueError("duplicate workflow id")
        return self


class Init(BaseModel):
    tenantId: Key
    locale: str = "vi-VN"
    rules: list[str] = Field(default_factory=list, max_length=32)
    formSchemaSummary: Summary | None = None
    conversation: Conversation | None = None

    @model_validator(mode="after")
    def configured(self):
        if self.conversation is None and self.formSchemaSummary is None:
            raise ValueError("form or conversation required")
        return self
    outputCatalogue: list[str] = Field(default_factory=lambda: ["text", "question", "field_proposal", "confirm"])


class Context(BaseModel):
    draftId: Key | None = None
    workflowId: Key | None = None
    screen: str = ""
    currentValues: dict = Field(default_factory=dict)
    missingRequired: list[Key] = Field(default_factory=list)


class ActionResult(BaseModel):
    actionId: Key | None = None
    workflowId: Key | None = None
    draftId: Key | None = None
    form: Form | None = None
    ok: bool
    fieldErrors: dict[str, str] = Field(default_factory=dict)


ATTACHMENT_MIMES = {"image/png": "image", "image/jpeg": "image", "application/pdf": "file"}


class Attachment(BaseModel):
    """A file the user sent. Bytes are inline base64; the gateway already validated them."""
    kind: Literal["image", "file"]
    mime: str
    name: str = Field(default="", max_length=200)
    data: str = Field(min_length=1, max_length=7_500_000)

    @model_validator(mode="after")
    def valid_file(self):
        if ATTACHMENT_MIMES.get(self.mime) != self.kind:
            raise ValueError("unsupported attachment type")
        try:
            base64.b64decode(self.data, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("attachment data is not base64") from None
        return self


class Turn(BaseModel):
    userMessage: Text | None = None
    context: Context
    attachments: list[Attachment] = Field(default_factory=list, max_length=5)
    event: Literal["action_result"] | None = None
    result: ActionResult | None = None

    @model_validator(mode="after")
    def check_input(self):
        if self.event:
            if self.result is None or self.userMessage is not None or self.attachments:
                raise ValueError("action_result requires result only")
        elif self.result is not None or not ((self.userMessage or "").strip() or self.attachments):
            raise ValueError("userMessage or attachments required")
        return self


class Chat(BaseModel):
    sessionId: Key
    input: Turn
    requiredOutputSchema: dict


class Candidate(BaseModel):
    field_key: Key
    value: Text
    evidence: Text


class Extraction(BaseModel):
    items: list[Candidate] = Field(max_length=64)

class Decision(BaseModel):
    intent: Literal["answer", "open", "fill", "summary", "clarify"]
    workflowId: Key | None = None
    reply: Text | None = None
