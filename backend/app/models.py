"""Pydantic-схемы API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DialogCreate(BaseModel):
    user: str = Field(default="Технолог", max_length=80)
    title: str | None = Field(default=None, max_length=200)


class MessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    user: str = Field(default="Технолог", max_length=80)


class FeedbackCreate(BaseModel):
    verdict: Literal["suitable", "unsuitable"]
    comment: str = Field(default="", max_length=4000)
    user: str = Field(default="Технолог", max_length=80)


class SourceOut(BaseModel):
    ord: int
    doc_id: str
    doc_title: str
    doc_short: str = ""
    page: int
    quote: str
    section: str = ""
    kind: str = "text"
    verified: bool = False
    filename: str = ""


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    status: str
    error: str | None = None
    duration_ms: int | None = None
    created_at: str
    model: str | None = None
    sources: list[SourceOut] = []
    feedback: dict | None = None


class DialogOut(BaseModel):
    id: str
    title: str
    user: str
    created_at: str
    updated_at: str
    message_count: int = 0
    last_status: str | None = None
    last_question: str | None = None
    feedback_verdict: str | None = None


class DialogDetail(DialogOut):
    messages: list[MessageOut] = []
