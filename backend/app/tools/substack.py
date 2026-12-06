"""Approved Substack actions for Artemis's structured tool runner."""

from app.application.literary import LiteraryWorkshop
from app.application.substack import submit_discussion
from app.domain.models import RiskLevel, Tool, ToolInvocation, ToolResult
from app.infrastructure.service_secrets import protected_service_secret
from app.infrastructure.substack_http import (
    SESSION_SECRET,
    ArticleComment,
    CommentReply,
    Discussion,
    NoteReply,
)

CAPABILITY = "substack.discussion"
OPERATIONS = (
    ("substack.comment", "Comenta un artículo en Substack.", ArticleComment),
    ("substack.reply_comment", "Responde a un comentario en Substack.", CommentReply),
    ("substack.reply_note", "Responde a una Note de Substack.", NoteReply),
)


class DiscussionTool:
    def __init__(
        self, workshop: LiteraryWorkshop, name: str, description: str, model: type[Discussion],
    ) -> None:
        self.workshop = workshop
        self.model = model
        self.definition = Tool(
            name=name,
            description=description,
            risk_level=RiskLevel.WRITE,
            requires_approval=True,
            timeout_seconds=25,
            input_example={},
        )

    async def invoke(self, invocation: ToolInvocation) -> ToolResult:
        if self.workshop.pool is None:
            raise RuntimeError("No se puede registrar la operación en PostgreSQL.")
        action = self.model.model_validate(invocation.input)
        result = await submit_discussion(
            self.workshop.pool, protected_service_secret(SESSION_SECRET), action,
            require_live_verification=True,
        )
        if result["state"] != "sent":
            raise ValueError(f"Substack no confirmó la operación ({result['state']}).")
        return ToolResult(
            invocation_id=invocation.id, output={"remote_id": str(result["remote_id"])},
        )
