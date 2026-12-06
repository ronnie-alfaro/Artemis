from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.literary import (
    LiteraryWorkshop,
    ProjectQuery,
    RevisionConflict,
    SaveManuscript,
)
from app.domain.models import RiskLevel, ToolInvocation
from app.tools.literary import LiteraryTool


def test_contract_validates_project_id_and_disallows_extra_fields() -> None:
    project_id = uuid4()
    assert ProjectQuery.model_validate({"project_id": str(project_id)}).project_id == project_id
    with pytest.raises(ValidationError):
        SaveManuscript.model_validate({"title": "El infinito", "publish": True})


@pytest.mark.asyncio
async def test_stale_save_cannot_report_a_new_revision() -> None:
    workshop = LiteraryWorkshop()
    workshop.pool = AsyncMock()
    workshop.pool.fetchval.return_value = None
    with pytest.raises(RevisionConflict):
        await workshop.save(SaveManuscript(
            project_id=uuid4(), expected_revision=2, title="Segunda revisión",
        ))


@pytest.mark.asyncio
async def test_query_tool_returns_local_projects() -> None:
    workshop = LiteraryWorkshop()
    workshop.pool = AsyncMock()
    workshop.pool.fetch.return_value = []
    result = await LiteraryTool(workshop, save=False).invoke(ToolInvocation(
        tool_name="literary.query", agent_name="artemis", input={}, risk_level=RiskLevel.READ,
    ))
    assert result.output == {"result": '{"projects": []}'}
