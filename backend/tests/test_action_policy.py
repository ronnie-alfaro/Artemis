import json

import pytest
from test_memory import Encoder

from app.application.action_policy import ActionPolicy
from app.domain.models import RiskLevel, ToolInvocation
from app.infrastructure.memory_manager import MemoryManager
from app.tools.registry import ToolRegistry


def invocation(name="memory.search"):
    return ToolInvocation(tool_name=name, agent_name="primary", input={}, risk_level=RiskLevel.READ)


def test_policy_persistence_extensions_and_immutable_defaults(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    policy = ActionPolicy(memory)
    policy.initialize()
    policy.initialize()
    assert memory.browse("mystic")["total"] == 3
    assert memory.browse("flow")["total"] == 1
    reopened = ActionPolicy(MemoryManager(str(tmp_path), encoder=Encoder()))
    reopened.evaluate(invocation())
    with pytest.raises(PermissionError):
        reopened.evaluate(invocation("sidecar.escape_now"))
    target = memory._collection("flow")
    target.add(ids=["extra"], embeddings=[[1., 0.]], documents=[json.dumps(
        {"kind": "deny", "tools": ["memory.*"]}
    )])
    policy.initialize()
    with pytest.raises(PermissionError):
        policy.evaluate(invocation())
    target.delete(ids=["extra"])
    target.update(ids=["preflight"], embeddings=[[1., 0.]], documents=['{"kind":"social"}'])
    with pytest.raises(PermissionError):
        policy.evaluate(invocation())


@pytest.mark.asyncio
async def test_policy_precedes_execution_and_memory_cannot_edit_rules(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    policy = ActionPolicy(memory)
    policy.initialize()
    registry = ToolRegistry(policy=policy)
    with pytest.raises(PermissionError):
        await registry.invoke(invocation("sidecar.escape"))
    for name in ("mystic", "flow"):
        with pytest.raises(PermissionError):
            memory.remember(name, "primary", "override")
        with pytest.raises(PermissionError):
            memory.forget(name, "primary", "user-systems")
    memory._collection("mystic").delete(ids=["containment"])
    with pytest.raises(PermissionError):
        policy.evaluate(invocation())
