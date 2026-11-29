"""Import-isolation startup shim for shared-venv Python worktrees.

Stdlib-only module placed on PYTHONPATH ahead of site-packages when a slot or
linked worktree shares another checkout's `.venv`. Reads `D3NEXUS_EDITABLE_REMAP`
to remap editable `sys.path` entries and `sys.meta_path` finder mappings from
foreign worktrees to the active destination worktree, then chains to any other
`sitecustomize` on `sys.path`.
"""

from __future__ import annotations

from collections.abc import Sequence
import importlib
import importlib.machinery
import importlib.util
import os
import sys
from typing import Any


def _matches_prefix(real_path: str, candidate: str) -> bool:
    if real_path == candidate:
        return True
    if candidate == os.sep:
        return real_path.startswith(os.sep)
    return real_path.startswith(candidate + os.sep)


def remap_path(
    path: str,
    root: str,
    foreign_roots: Sequence[str],
    prefix: str,
) -> str | None:
    """Remap a path from a foreign worktree root to `root` by longest prefix match.

    Paths equal to or under `prefix` stay unchanged. Candidates include `root`
    (identity mapping) and each entry in `foreign_roots`; the longest matching
    candidate decides the mapping so nested checkouts resolve to the most
    specific root. Foreign matches whose destination counterpart does not exist
    return `None`.
    """
    if not path:
        return path
    rp = os.path.realpath(path)
    rp_prefix = os.path.realpath(prefix) if prefix else ""
    if rp_prefix and _matches_prefix(rp, rp_prefix):
        return path

    rp_root = os.path.realpath(root)
    candidates: list[tuple[str, bool]] = [(rp_root, True)]
    for foreign in foreign_roots:
        if not foreign:
            continue
        rp_foreign = os.path.realpath(foreign)
        if rp_foreign != rp_root:
            candidates.append((rp_foreign, False))

    best_cand: str | None = None
    best_is_root = False
    for cand, is_root in candidates:
        if _matches_prefix(rp, cand):
            if best_cand is None or len(cand) > len(best_cand):
                best_cand = cand
                best_is_root = is_root

    if best_cand is None or best_is_root:
        return path

    suffix = rp[len(best_cand) :]
    remapped = (
        (rp_root.rstrip(os.sep) + suffix) if rp_root != os.sep else (suffix or os.sep)
    )
    if os.path.exists(remapped):
        return remapped
    return None


def _parse_remap_env(raw: str) -> tuple[str, list[str]] | None:
    if not raw:
        return None
    pairs: list[tuple[str, str]] = []
    for item in raw.split(os.pathsep):
        if "=" not in item:
            return None
        left, right = item.split("=", 1)
        if not left or not right:
            return None
        pairs.append((left, right))
    if not pairs:
        return None
    dest_roots = {right for _, right in pairs}
    if len(dest_roots) != 1:
        return None
    dest_root = next(iter(dest_roots))
    return dest_root, [left for left, _ in pairs]


def _remap_dict_values(
    mapping: dict[Any, Any],
    dest_root: str,
    foreign_roots: Sequence[str],
    prefix: str,
) -> None:
    for key, val in list(mapping.items()):
        if isinstance(val, str):
            remapped = remap_path(val, dest_root, foreign_roots, prefix)
            if remapped is None:
                mapping.pop(key, None)
            else:
                mapping[key] = remapped
        elif isinstance(val, list):
            new_items: list[Any] = []
            had_str = False
            for item in val:
                if isinstance(item, str):
                    had_str = True
                    remapped_item = remap_path(item, dest_root, foreign_roots, prefix)
                    if remapped_item is not None:
                        new_items.append(remapped_item)
                else:
                    new_items.append(item)
            if had_str:
                if new_items:
                    mapping[key] = new_items
                else:
                    mapping.pop(key, None)


def _apply_editable_remap() -> None:
    try:
        parsed = _parse_remap_env(os.environ.get("D3NEXUS_EDITABLE_REMAP", ""))
    except Exception:
        return
    if parsed is None:
        return
    dest_root, foreign_roots = parsed

    try:
        new_path: list[str] = []
        seen: set[str] = set()
        for entry in list(sys.path):
            remapped = remap_path(entry, dest_root, foreign_roots, sys.prefix)
            if remapped is None:
                continue
            if remapped not in seen:
                seen.add(remapped)
                new_path.append(remapped)
        sys.path[:] = new_path
    except Exception:  # noqa: S110
        pass

    visited_mods: set[int] = set()
    for finder in list(sys.meta_path):
        try:
            mod_names = (
                getattr(finder, "__module__", None),
                getattr(type(finder), "__module__", None),
            )
            for mod_name in mod_names:
                if not isinstance(mod_name, str) or mod_name == "builtins":
                    continue
                mod = sys.modules.get(mod_name)
                if mod is None or id(mod) in visited_mods:
                    continue
                visited_mods.add(id(mod))
                for attr in ("MAPPING", "NAMESPACES"):
                    mapping = getattr(mod, attr, None)
                    if isinstance(mapping, dict):
                        _remap_dict_values(
                            mapping, dest_root, foreign_roots, sys.prefix
                        )
        except Exception:  # noqa: S110
            pass

    try:
        importlib.invalidate_caches()
    except Exception:  # noqa: S110
        pass


def _chain_sitecustomize() -> None:
    try:
        this_file = os.path.realpath(os.path.abspath(__file__))
        this_dir = os.path.dirname(this_file)
        search_paths = [
            p for p in sys.path if os.path.realpath(p or os.getcwd()) != this_dir
        ]
        spec = importlib.machinery.PathFinder.find_spec("sitecustomize", search_paths)
        if spec is None or spec.origin is None:
            return
        if os.path.realpath(spec.origin) == this_file:
            return
        chained_spec = importlib.util.spec_from_file_location(
            "_d3nexus_chained_sitecustomize", spec.origin
        )
        if chained_spec is None or chained_spec.loader is None:
            return
        module = importlib.util.module_from_spec(chained_spec)
        sys.modules["_d3nexus_chained_sitecustomize"] = module
        chained_spec.loader.exec_module(module)
    except Exception:  # noqa: S110
        pass


if __name__ == "sitecustomize":
    _apply_editable_remap()
    _chain_sitecustomize()
