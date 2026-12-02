from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, field_validator

RELATIVE_NOTICE = re.compile(
    r"^en\s+(\d{1,8})\s+(segundos?|minutos?|horas?|d[ií]as?)\s+"
    r"(?:av[ií]same|recu[eé]rdame)\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)
CANCEL_SCHEDULE = re.compile(r"^cancela(?:r)? (?:la tarea )?(\S+)$", re.IGNORECASE)


class ResultCondition(BaseModel):
    path: str = Field(min_length=1, max_length=256)
    operator: Literal[
        "equals",
        "not_equals",
        "contains",
        "gt",
        "gte",
        "lt",
        "lte",
        "exists",
        "not_exists",
        "is_empty",
        "changed",
    ] = "equals"
    value: JsonValue = None


class TimeTrigger(BaseModel):
    kind: Literal["time"] = "time"
    at: AwareDatetime


class ToolTrigger(BaseModel):
    kind: Literal["tool"] = "tool"
    tool_name: str = Field(min_length=1, max_length=128)
    input: dict[str, JsonValue] = Field(default_factory=dict)
    condition: ResultCondition
    interval_seconds: int = Field(default=60, ge=10, le=604800)


class JobTrigger(BaseModel):
    kind: Literal["job"]
    skill: Literal["codex", "antigravity"]
    job_id: str = Field(pattern=r"^[0-9a-fA-F-]{8,36}$")
    status: Literal["finished", "completed", "failed"] = "finished"


ReminderTrigger = Annotated[TimeTrigger | ToolTrigger | JobTrigger, Field(discriminator="kind")]


class ReminderScope(BaseModel):
    channel: Literal["whatsapp", "telegram"]
    agent: str
    conversation: UUID


class ScheduledAction(BaseModel):
    capability: str = Field(min_length=1, max_length=128)
    command: str = Field(min_length=1, max_length=4096)


class ReminderCreate(BaseModel):
    message: str = Field(min_length=1, max_length=4096)
    trigger: ReminderTrigger
    request_id: UUID | None = None

    @field_validator("message", mode="before")
    @classmethod
    def trim_message(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ChatReminderCreate(ReminderCreate):
    scope: ReminderScope
    action: ScheduledAction | None = None


class Reminder(BaseModel):
    id: UUID
    message: str
    trigger: ReminderTrigger
    status: Literal["active", "paused", "firing", "executing", "completed", "cancelled"]
    next_check_at: datetime | None
    created_at: datetime
    updated_at: datetime
    last_checked_at: datetime | None = None
    last_value: str | None = None
    last_error: str | None = None
    notification_id: UUID | None = None
    last_hash: str | None = Field(default=None, exclude=True)
    scope: ReminderScope | None = None
    action: ScheduledAction | None = None
    action_result: str | None = None


class ReminderStateUpdate(BaseModel):
    status: Literal["active", "paused"]


class ReminderPreview(BaseModel):
    matched: bool
    values: list[JsonValue]
    output: dict[str, JsonValue]
