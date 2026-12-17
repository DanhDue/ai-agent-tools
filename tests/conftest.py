"""Session-scoped pytest fixtures for hermetic test environment isolation."""

from __future__ import annotations

from collections.abc import Iterator
import os

import pytest

_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


@pytest.fixture(scope="session", autouse=True)
def _strip_ambient_git_env() -> Iterator[None]:
    """Strip ambient Git repo-pointer variables for the pytest session and restore on teardown."""
    saved = {k: os.environ[k] for k in _AMBIENT_GIT_VARS if k in os.environ}
    for key in _AMBIENT_GIT_VARS:
        os.environ.pop(key, None)
    try:
        yield
    finally:
        for key in _AMBIENT_GIT_VARS:
            os.environ.pop(key, None)
        os.environ.update(saved)
