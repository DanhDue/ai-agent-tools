#!/usr/bin/env python3
"""Canonical selective task-reviewer policy and review_tier validation.

Standard library only. Shared by `check_task_contract.py`, `lifecycle_runner.py`,
and `resume_context.py` so review tier validation, high-risk labels, and
non-test production module counting never drift across stages.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
_KIT_ROOT = _SCRIPTS_DIR.parent
_IMPL_SCRIPTS_DIR = (
    _KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)


def _load_project_charter() -> Any:
    charter_path = (_SCRIPTS_DIR / "project_charter.py").resolve()
    existing = sys.modules.get("project_charter")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == charter_path:
            return existing
    spec = importlib.util.spec_from_file_location("project_charter", str(charter_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load project_charter from {charter_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["project_charter"] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        if existing is not None:
            sys.modules["project_charter"] = existing
        else:
            sys.modules.pop("project_charter", None)
        raise
    return module


if TYPE_CHECKING:
    import project_charter
    from project_charter import Charter
else:
    project_charter = _load_project_charter()
    Charter = project_charter.Charter

ALLOWED_REVIEW_TIERS: tuple[str, ...] = ("full", "standard", "skip")
HIGH_RISK_LABELS: frozenset[str] = frozenset(
    {"security", "architecture", "concurrency", "contract"}
)
_ALLOWED_TIERS_TEXT = ", ".join(ALLOWED_REVIEW_TIERS)
_FALLBACK_TEST_DIRS = frozenset({"tests", "test", "__tests__"})


def _load_registry_is_test() -> Callable[[str], bool] | None:
    reg_path = _IMPL_SCRIPTS_DIR / "_stack_lifecycle_registry.py"
    existing = sys.modules.get("_stack_lifecycle_registry")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == reg_path.resolve():
            return existing.TriageSurfaceRegistry.is_test_file
    if not reg_path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "_stack_lifecycle_registry", reg_path
        )
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules["_stack_lifecycle_registry"] = module
        spec.loader.exec_module(module)
        return module.TriageSurfaceRegistry.is_test_file
    except Exception:
        sys.modules.pop("_stack_lifecycle_registry", None)
        return None


_REGISTRY_IS_TEST: Callable[[str], bool] | None = _load_registry_is_test()


def _normalize_rel_path(path: str) -> str:
    norm = path.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _fallback_is_test(path: str) -> bool:
    norm = _normalize_rel_path(path)
    if not norm:
        return False
    posix = PurePosixPath(norm)
    if any(part.lower() in _FALLBACK_TEST_DIRS for part in posix.parts[:-1]):
        return True
    name = posix.name
    return (
        name.startswith("test_")
        or posix.stem.endswith("_test")
        or ".test." in name
        or ".spec." in name
    )


def _default_is_test(path: str) -> bool:
    if _REGISTRY_IS_TEST is not None:
        return bool(_REGISTRY_IS_TEST(path))
    return _fallback_is_test(path)


def _strip_matching_quotes(value: str) -> str:
    stripped = value.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ('"', "'"):
        return stripped[1:-1].strip()
    return stripped


def validate_review_tier(raw: str | None) -> str:
    """Strictly validate a frontmatter `review_tier` value at design time."""
    if raw is None:
        return "standard"
    val = _strip_matching_quotes(raw).lower()
    if val not in ALLOWED_REVIEW_TIERS:
        raise ValueError(f"review_tier {val!r} must be one of: {_ALLOWED_TIERS_TEXT}")
    return val


def coerce_review_tier(raw: str | None) -> str:
    """Leniently normalize a runtime `review_tier` value without raising."""
    if raw is None:
        return "standard"
    val = _strip_matching_quotes(raw).lower()
    if val in ALLOWED_REVIEW_TIERS:
        return val
    return "standard"


def count_non_test_production_modules(
    changed_paths: Iterable[str],
    *,
    charter: Charter | None = None,
    is_test: Callable[[str], bool] | None = None,
) -> list[str]:
    """Return deduplicated production module paths in encounter order."""
    test_fn = is_test if is_test is not None else _default_is_test
    result: list[str] = []
    seen: set[str] = set()
    for raw_path in changed_paths:
        norm = _normalize_rel_path(raw_path)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        if project_charter.is_production_path(norm, charter, test_fn):
            result.append(norm)
    return result


def needs_task_review(
    *,
    review_tier: str | None,
    labels: Iterable[str],
    changed_paths: Iterable[str],
    deviations_from_task: Iterable[str] = (),
    charter: Charter | None = None,
    is_test: Callable[[str], bool] | None = None,
) -> bool:
    """Decide whether a task requires an LLM `task-reviewer` pass."""
    tier = coerce_review_tier(review_tier)
    if tier == "full" or any(str(d).strip() for d in deviations_from_task):
        return True
    if tier == "skip":
        return False
    normalized_labels = {str(x).strip().lower() for x in labels if str(x).strip()}
    if normalized_labels & HIGH_RISK_LABELS:
        return True
    prod_modules = count_non_test_production_modules(
        changed_paths, charter=charter, is_test=is_test
    )
    return len(prod_modules) > 2
