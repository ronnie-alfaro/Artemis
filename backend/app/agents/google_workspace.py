from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.application.approvals import ApprovalStore
from app.domain.models import (
    Agent,
    AgentCapability,
    AgentRequest,
    AgentResponse,
    AgentResult,
    ApprovalRequest,
    RiskLevel,
)
from app.domain.skills import GOOGLE_CAPABILITY
from app.infrastructure.config_cipher import ConfigurationEncryptionError
from app.infrastructure.google_workspace import GoogleError, GoogleWorkspace

WRITE_ACTIONS = {
    "event_create",
    "event_update",
    "doc_create",
    "doc_append",
    "doc_replace",
    "file_create",
    "file_update",
    "file_rename",
}
CONFIRM = {"confirmo", "confirmar", "sí", "si", "yes"}
CANCEL = {"cancelar", "cancela", "no"}


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "calendars",
        "events",
        "event_read",
        "event_create",
        "event_update",
        "files",
        "doc_read",
        "doc_create",
        "doc_append",
        "doc_replace",
        "file_read",
        "file_create",
        "file_update",
        "file_rename",
    ]
    id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,200}$")
    calendar: str = Field(default="primary", pattern=r"^[a-zA-Z0-9_@.#+-]{1,254}$")
    title: str | None = Field(default=None, min_length=1, max_length=250)
    start: datetime | None = None
    end: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=250)
    text: str | None = Field(default=None, min_length=1, max_length=12000)
    query: str | None = Field(default=None, max_length=200)
    find: str | None = Field(default=None, min_length=1, max_length=1000)
    page: str | None = Field(default=None, max_length=1000)

    def validate_fields(self) -> None:
        needs_id = {
            "event_read",
            "event_update",
            "doc_read",
            "doc_append",
            "doc_replace",
            "file_read",
            "file_update",
            "file_rename",
        }
        if self.action in needs_id and not self.id:
            raise GoogleError("Indica el ID exacto del evento o archivo.")
        if (
            self.action in {"event_create", "doc_create", "file_rename", "file_create"}
            and not self.title
        ):
            raise GoogleError("Indica el título.")
        if (
            self.action in {"doc_append", "doc_replace", "file_create", "file_update"}
            and not self.text
        ):
            raise GoogleError("Indica el texto para guardar.")
        if self.action == "doc_replace" and not self.find:
            raise GoogleError("Indica el texto que quieres sustituir en find.")
        all_day = self.start_date is not None or self.end_date is not None
        if all_day:
            if self.action not in {"event_create", "event_update"}:
                raise GoogleError("Para consultar un periodo usa start y end con zona horaria.")
            if self.start or self.end or not self.start_date or not self.end_date:
                raise GoogleError("Para un evento de día completo indica start_date y end_date.")
            if self.start_date >= self.end_date:
                raise GoogleError("El fin de un evento de día completo es una fecha exclusiva.")
        elif self.action == "event_create" and (self.start is None or self.end is None):
            raise GoogleError("Indica el inicio y fin del evento.")
        if any(value is not None and value.utcoffset() is None for value in (self.start, self.end)):
            raise GoogleError("Incluye el desfase horario en cada fecha ISO 8601.")
        if self.start and self.end and self.start >= self.end:
            raise GoogleError("El fin debe ser posterior al inicio.")
        if self.action == "event_update" and not any(
            (
                self.title,
                self.start,
                self.end,
                self.text,
                self.location,
                all_day,
            )
        ):
            raise GoogleError("Indica los campos que quieres modificar.")


class GoogleWorkspaceAgent:
    definition = Agent(
        name="google",
        version="1.0.0",
        purpose="Consulta y modifica Google Workspace.",
        risk_level=RiskLevel.WRITE,
        capabilities=[
            AgentCapability(
                name=GOOGLE_CAPABILITY,
                description="Consulta Google Calendar, Drive y Docs.",
                help_text=(
                    'Usa comando JSON {"action":"events"} o "calendars", "event_read", '
                    '"files", "doc_read", "event_create", '
                    '"event_update", "doc_create", "doc_append", "doc_replace", '
                    '"file_read", "file_create", "file_update", "file_rename". '
                    "file_read, file_create y file_update trabajan con archivos de texto plano. "
                    "doc_replace usa find para el texto a buscar y text para el reemplazo. "
                    "Campos opcionales: calendar (por defecto primary), "
                    "start y end (ISO 8601 con desfase), "
                    "start_date y end_date (AAAA-MM-DD y fin exclusivo para día completo), "
                    "location (ubicación del evento), "
                    "id (ID exacto), title, text, query (buscar nombre en Drive), "
                    "page (nextPageToken). "
                    "En eventos text es la descripción. Consulta IDs antes de editar. "
                    "Las escrituras requieren que el usuario confirme directamente en el chat."
                ),
            )
        ],
    )

    def __init__(self, approvals: ApprovalStore) -> None:
        self.approvals = approvals
        self.google = GoogleWorkspace()

    async def execute(
        self, conversation: UUID, op: Operation, event_id: str = ""
    ) -> dict[str, Any]:
        calendar = quote(op.calendar, safe="")
        events = f"/calendar/v3/calendars/{calendar}/events"
        drive = "/drive/v3/files"
        docs = "/v1/documents"
        event_fields = "id,summary,start,end,location,description,htmlLink"
        if op.action == "calendars":
            return await self.google.request(
                conversation,
                "GET",
                "/calendar/v3/users/me/calendarList",
                params={
                    "maxResults": 20,
                    "pageToken": op.page,
                    "fields": "nextPageToken,items(id,summary,primary,accessRole,timeZone)",
                },
            )
        if op.action == "event_read":
            return await self.google.request(
                conversation,
                "GET",
                f"{events}/{op.id}",
                params={"fields": event_fields},
            )
        if op.action == "events":
            start = op.start or datetime.now(UTC)
            end = op.end or start + timedelta(days=7)
            if end <= start:
                raise GoogleError("Elige un intervalo de fechas válido.")
            return await self.google.request(
                conversation,
                "GET",
                events,
                params={
                    "timeMin": start.isoformat(),
                    "timeMax": end.isoformat(),
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "maxResults": 20,
                    "pageToken": op.page,
                    "fields": "nextPageToken,items(id,summary,start,end,location,htmlLink)",
                },
            )
        if op.action in {"event_create", "event_update"}:
            body: dict[str, Any] = {}
            if op.title is not None:
                body["summary"] = op.title
            if op.text is not None:
                body["description"] = op.text
            if op.location is not None:
                body["location"] = op.location
            if op.start_date and op.end_date:
                body["start"] = {"date": op.start_date.isoformat()}
                body["end"] = {"date": op.end_date.isoformat()}
            for key, value in (("start", op.start), ("end", op.end)):
                if value is not None:
                    body[key] = {"dateTime": value.isoformat()}
            if op.action == "event_create":
                body["id"] = event_id
                return await self.google.request(
                    conversation,
                    "POST",
                    events,
                    body=body,
                    params={"fields": event_fields},
                )
            return await self.google.request(
                conversation,
                "PATCH",
                f"{events}/{op.id}",
                body=body,
                params={"fields": event_fields},
            )
        if op.action == "files":
            query = "trashed = false"
            if op.query:
                name = op.query.replace("\\", "\\\\").replace("'", "\\'")
                query += f" and name contains '{name}'"
            return await self.google.request(
                conversation,
                "GET",
                drive,
                params={
                    "q": query,
                    "pageSize": 20,
                    "pageToken": op.page,
                    "fields": "nextPageToken,files(id,name,mimeType,webViewLink)",
                },
            )
        if op.action == "file_rename":
            return await self.google.request(
                conversation, "PATCH", f"{drive}/{op.id}", body={"name": op.title}
            )
        if op.action == "doc_read":
            document = await self.google.request(conversation, "GET", f"{docs}/{op.id}")
            content = document.get("body", {}).get("content", [])
            return {"title": document.get("title"), "text": document_text(content)[:10000]}
        if op.action in {"file_read", "file_update"}:
            metadata = await self.google.request(
                conversation,
                "GET",
                f"{drive}/{op.id}",
                params={"fields": "id,name,mimeType,size"},
            )
            if metadata.get("mimeType") != "text/plain":
                raise GoogleError("Esta operación admite archivos de texto plano de Drive.")
            if op.action == "file_read":
                result = await self.google.request(
                    conversation,
                    "GET",
                    f"{drive}/{op.id}",
                    params={"alt": "media"},
                    read_text=True,
                )
                return {"name": metadata.get("name"), **result}
            return await self.google.upload_text(conversation, {}, str(op.text), op.id)
        if op.action == "file_create":
            return await self.google.upload_text(
                conversation,
                {"name": str(op.title)},
                str(op.text),
                None,
            )
        if op.action == "doc_create":
            if not op.text:
                document = await self.google.request(
                    conversation,
                    "POST",
                    docs,
                    body={"title": op.title},
                )
                return {"id": document["documentId"], "title": document.get("title")}
            return await self.google.upload_text(
                conversation,
                {
                    "name": str(op.title),
                    "mimeType": "application/vnd.google-apps.document",
                },
                op.text,
                None,
            )
        change = (
            {
                "replaceAllText": {
                    "containsText": {"text": op.find, "matchCase": True},
                    "replaceText": op.text,
                }
            }
            if op.action == "doc_replace"
            else {"insertText": {"endOfSegmentLocation": {}, "text": op.text}}
        )
        return await self.google.request(
            conversation,
            "POST",
            f"{docs}/{op.id}:batchUpdate",
            body={"requests": [change]},
        )

    async def run(self, request: AgentRequest) -> AgentResponse:
        message = request.message
        text = message.content.strip()
        output = ""
        try:
            if message.channel.name != "whatsapp":
                raise GoogleError("Google Workspace se vincula a un chat de WhatsApp.")
            if text.casefold() == "google vincular":
                output = f"ID de este chat para vincular Google: {message.conversation_id}"
            elif text.casefold() in CONFIRM | CANCEL:
                if request.context.get("google_direct_chat") != "true":
                    raise GoogleError("Escribe confirmo o cancelar directamente en el chat.")
                pending = self.approvals.pending_for_conversation(
                    message.conversation_id, agent_name="google"
                )
                if (
                    len(pending) != 1
                    or str(pending[0].id) != request.context.get("google_approval_id")
                ):
                    raise GoogleError("Este chat no tiene una única operación de Google pendiente.")
                if text.casefold() in CANCEL:
                    self.approvals.reject(pending[0].id)
                    await self.approvals.flush()
                    output = "Operación cancelada."
                else:
                    approval = self.approvals.approve(pending[0].id)
                    await self.approvals.flush()
                    output = format_output(await self.approve_operation(approval))
            else:
                if text.casefold().startswith("google "):
                    text = text.split(maxsplit=1)[1]
                operation = Operation.model_validate_json(text)
                operation.validate_fields()
                if operation.action in WRITE_ACTIONS:
                    await self.google.load(str(message.conversation_id))
                    pending = self.approvals.pending_for_conversation(
                        message.conversation_id, agent_name="google"
                    )
                    if pending:
                        raise GoogleError("Confirma o cancela primero la operación pendiente.")
                    self.approvals.create(
                        conversation_id=message.conversation_id,
                        agent_name="google",
                        tool_name="google.write",
                        parameters={"operation": operation.model_dump_json()},
                        reason="Modificar Google Workspace",
                        idempotency_key=f"{message.id}:google.write",
                    )
                    await self.approvals.flush()
                    preview = format_output(operation.model_dump(mode="json", exclude_none=True))
                    output = f"Cambio preparado en Google\n{preview}\nResponde confirmo o cancelar."
                else:
                    output = format_output(await self.execute(message.conversation_id, operation))
        except ValidationError:
            output = "Usa google vincular o indica una operación válida de Google Workspace."
        except (GoogleError, ConfigurationEncryptionError) as error:
            output = str(error)
        return AgentResponse(
            result=AgentResult(
                agent_name="google",
                content=output,
                metadata={"execution_id": str(request.execution_id)},
            )
        )

    async def approve_operation(self, approval: ApprovalRequest) -> dict[str, Any]:
        try:
            operation = Operation.model_validate_json(approval.parameters["operation"])
            operation.validate_fields()
            if operation.action not in WRITE_ACTIONS:
                raise GoogleError("Operación de escritura inválida.")
            result = await self.execute(approval.conversation_id, operation, approval.id.hex)
        except (GoogleError, ConfigurationEncryptionError, ValidationError) as error:
            self.approvals.mark_failed(approval.id, {"error": str(error)})
            await self.approvals.flush()
            return {"error": str(error)}
        self.approvals.mark_executed(approval.id, {"response": format_output(result)})
        await self.approvals.flush()
        return result


def document_text(value: Any) -> str:
    if isinstance(value, list):
        return "".join(document_text(item) for item in value)
    if not isinstance(value, dict):
        return ""
    if "textRun" in value:
        return str(value["textRun"].get("content", ""))
    return "".join(document_text(item) for item in value.values())


def format_output(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)[:12500]
