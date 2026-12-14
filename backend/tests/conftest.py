"""Give app instances, including those created during collection, offline policy storage."""
from tempfile import TemporaryDirectory

import pytest

from app.application.action_policy import ActionPolicy
from app.infrastructure.memory_manager import MemoryManager


def pytest_sessionstart(session):
    directory = TemporaryDirectory(prefix="artemis-tests-")
    session.config.add_cleanup(directory.cleanup)
    patch = pytest.MonkeyPatch()
    session.config.add_cleanup(patch.undo)
    patch.setenv("ARTEMIS_MEMORY_DIR", directory.name)
    embed = MemoryManager._embed

    def offline_embedding(manager, text):
        if manager._encoder is not None:
            return embed(manager, text)
        return [[1.0, 0.0]]

    patch.setattr(MemoryManager, "_embed", offline_embedding)
    ActionPolicy(MemoryManager()).initialize()
