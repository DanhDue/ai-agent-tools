#!/usr/bin/env bash
# Bootstrap a freshly created git worktree so it can actually build/run
# this project. Run this after using-git-worktrees has created the
# worktree. It can be run from ANY checkout of this repo (main checkout
# or any worktree) -- REPO_ROOT below always resolves to the MAIN
# checkout via the shared git common dir, never to whichever worktree
# happens to be the current directory.
#
# This project uses Swift Package Manager, not CocoaPods, so there is no
# `pod install` step -- SPM resolves automatically on the first iOS build.
#
# Usage: bootstrap_worktree.sh <worktree_path>
set -euo pipefail

if [ "$#" -ne 1 ]; then
  echo "Usage: $0 <worktree_path>" >&2
  exit 1
fi

WORKTREE_PATH="$1"

if [ ! -d "$WORKTREE_PATH" ]; then
  echo "Worktree path does not exist: $WORKTREE_PATH" >&2
  exit 1
fi

# --git-common-dir points at the MAIN checkout's .git directory from every
# worktree, so its parent is the main checkout. --show-toplevel would give
# the worktree itself instead, which has no secureFiles/ yet. Resolve it
# from WORKTREE_PATH, never from the current directory: run from another
# repository, the current directory would seed that repository's caches.
GIT_COMMON_DIR="$(git -C "$WORKTREE_PATH" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || {
  echo "Not a git checkout: $WORKTREE_PATH" >&2
  exit 1
}
REPO_ROOT="$(dirname "$GIT_COMMON_DIR")"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KIT_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
WORKTREE_ABS="$(cd "$WORKTREE_PATH" && pwd)"
WORKTREE_NAME="$(basename "$WORKTREE_ABS")"

_strip_colon_entries() {
  local current="$1"
  local remove_list="$2"
  local result=""
  local rest="$current"
  local entry rem_rest rem skip

  while [ -n "$rest" ]; do
    if [[ "$rest" == *:* ]]; then
      entry="${rest%%:*}"
      rest="${rest#*:}"
    else
      entry="$rest"
      rest=""
    fi
    [ -z "$entry" ] && continue
    skip=0
    rem_rest="$remove_list"
    while [ -n "$rem_rest" ]; do
      if [[ "$rem_rest" == *:* ]]; then
        rem="${rem_rest%%:*}"
        rem_rest="${rem_rest#*:}"
      else
        rem="$rem_rest"
        rem_rest=""
      fi
      if [ -n "$rem" ] && [ "$entry" = "$rem" ]; then
        skip=1
        break
      fi
    done
    if [ "$skip" -eq 0 ]; then
      if [ -n "$result" ]; then
        result="${result}:${entry}"
      else
        result="$entry"
      fi
    fi
  done
  printf '%s' "$result"
}

_strip_isolation_env() {
  local cleaned_pp cleaned_path
  if [ -n "${PYTHONPATH:-}" ] && [ -n "${D3NEXUS_PYISO_PYTHONPATH:-}" ]; then
    cleaned_pp="$(_strip_colon_entries "$PYTHONPATH" "$D3NEXUS_PYISO_PYTHONPATH")"
    if [ -n "$cleaned_pp" ]; then
      export PYTHONPATH="$cleaned_pp"
    else
      unset PYTHONPATH
    fi
  fi
  if [ -n "${PATH:-}" ] && [ -n "${D3NEXUS_PYISO_PATH:-}" ]; then
    cleaned_path="$(_strip_colon_entries "$PATH" "$D3NEXUS_PYISO_PATH")"
    export PATH="$cleaned_path"
  fi
  unset UV_PROJECT_ENVIRONMENT VIRTUAL_ENV UV_NO_SYNC D3NEXUS_EDITABLE_REMAP \
    D3NEXUS_PYISO_PYTHONPATH D3NEXUS_PYISO_PATH D3NEXUS_PYISO_VENV
}

_csv_contains() {
  local csv="$1"
  local needle="$2"
  case ",${csv}," in
    *",${needle},"*) return 0 ;;
    *) return 1 ;;
  esac
}

_has_manifest_python_bootstrap() {
  local manifest="$WORKTREE_PATH/.agents/quality/python-quality.json"
  [ -f "$manifest" ] || return 1
  python3 -c '
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        data = json.load(f)
except Exception:
    sys.exit(1)
sys.exit(0 if isinstance(data, dict) and data.get("bootstrap") is not None else 1)
' "$manifest" 2>/dev/null
}

_ensure_worktree_hub_bridges_fallback() {
  local wt_parent_real wt_dir_real repo_real parent_dir
  repo_real="$(cd "$REPO_ROOT" && pwd -P)"
  wt_parent_real="$(cd "$(dirname "$WORKTREE_ABS")" && pwd -P)"
  wt_dir_real="$repo_real/.worktrees"
  [ "$wt_parent_real" = "$wt_dir_real" ] || return 0
  parent_dir="$(dirname "$repo_real")"

  local record meta mode rel target rest hub bridge
  while IFS= read -r -d '' record; do
    [ -n "$record" ] || continue
    meta="${record%%$'\t'*}"
    [ "$meta" != "$record" ] || continue
    mode="${meta%% *}"
    [ "$mode" = "120000" ] || continue
    rel="${record#*$'\t'}"
    case "$rel" in
      */*) continue ;;
    esac
    [ -L "$repo_real/$rel" ] || continue
    target="$(readlink "$repo_real/$rel" 2>/dev/null || true)"
    case "$target" in
      ../*) ;;
      *) continue ;;
    esac
    rest="${target#../}"
    hub="${rest%%/*}"
    if [ -z "$hub" ] || [ "$hub" = "." ] || [ "$hub" = ".." ]; then
      continue
    fi
    [ -d "$parent_dir/$hub" ] || continue
    bridge="$wt_dir_real/$hub"
    if [ -e "$bridge" ] || [ -L "$bridge" ]; then
      continue
    fi
    mkdir -p "$wt_dir_real"
    ln -s "../../$hub" "$bridge" 2>/dev/null || true
  done < <(git -C "$repo_real" ls-files -s -z 2>/dev/null || true)
}

_melos_has_bootstrap_hooks() {
  local melos_file="$WORKTREE_PATH/melos.yaml"
  [ -f "$melos_file" ] || return 1
  python3 -c '
import re, sys
from pathlib import Path

p = Path(sys.argv[1])
if not p.is_file():
    sys.exit(1)
in_bootstrap = False
bootstrap_indent = -1
for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
    line = raw.split("#", 1)[0].rstrip()
    if not line.strip():
        continue
    indent = len(line) - len(line.lstrip(" \t"))
    stripped = line.lstrip(" \t")
    if in_bootstrap and indent <= bootstrap_indent:
        in_bootstrap = False
        bootstrap_indent = -1
    if re.match(r"^postbootstrap\s*:", stripped):
        sys.exit(0)
    if re.match(r"^bootstrap\s*:", stripped):
        in_bootstrap = True
        bootstrap_indent = indent
        continue
    if in_bootstrap and re.match(r"^hooks\s*:", stripped):
        sys.exit(0)
sys.exit(1)
' "$melos_file" 2>/dev/null
}

_restore_ide_title_before_exit() {
  if [ -f "$STORAGE_ENGINE" ]; then
    python3 "$STORAGE_ENGINE" restore-ide-title --worktree "$WORKTREE_ABS" >/dev/null 2>&1 || true
  fi
}

_strip_isolation_env

# 0. Synchronize IDE window title & persistent repo bar colors (.vscode/settings.json)
# only when .vscode/settings.json is not git-tracked in the worktree, and copy gitignored
# local environment files (.env, .env.local) if present in REPO_ROOT.
if ! git -C "$WORKTREE_ABS" ls-files --error-unmatch .vscode/settings.json >/dev/null 2>&1; then
  if [ -f "$REPO_ROOT/.vscode/settings.json" ] && [ ! -f "$WORKTREE_ABS/.vscode/settings.json" ]; then
    mkdir -p "$WORKTREE_ABS/.vscode"
    cp "$REPO_ROOT/.vscode/settings.json" "$WORKTREE_ABS/.vscode/settings.json"
  fi
  if [ -f "$KIT_ROOT/scripts/resume_context.py" ]; then
    python3 "$KIT_ROOT/scripts/resume_context.py" \
      --workspace-root "$WORKTREE_ABS" \
      --sync-title \
      --epic "$WORKTREE_NAME" >/dev/null 2>&1 || true
  elif command -v d3nexus &>/dev/null; then
    d3nexus resume-context \
      --workspace-root "$WORKTREE_ABS" \
      --sync-title \
      --epic "$WORKTREE_NAME" >/dev/null 2>&1 || true
  fi
fi

for env_file in .env .env.local .env.development; do
  if [ -f "$REPO_ROOT/$env_file" ] && [ ! -f "$WORKTREE_ABS/$env_file" ]; then
    echo "Copying gitignored $env_file from main checkout into worktree..."
    cp "$REPO_ROOT/$env_file" "$WORKTREE_ABS/$env_file"
  fi
done

PYTHON_VENV_SEEDED=0
DART_TOOL_SEEDED=0
PYTHON_SEEDED_PROJECTS=""
NODE_SUBPROJECTS=""
if [ -f "$REPO_ROOT/Cargo.toml" ] && [ -f "$KIT_ROOT/scripts/worktree_gc.py" ]; then
  # Free the build folders of merged worktrees before the disk check of the seeding.
  python3 "$KIT_ROOT/scripts/worktree_gc.py" --repo-root "$REPO_ROOT" --sweep-merged-targets "$WORKTREE_ABS" ||
    echo "Warning: build folders of merged worktrees were not swept; continuing." >&2
fi
STORAGE_ENGINE="$KIT_ROOT/scripts/_worktree_storage.py"
if [ -f "$STORAGE_ENGINE" ]; then
  SEED_STATUS=0
  SEED_OUTPUT="$(python3 "$STORAGE_ENGINE" bootstrap-seed --repo-root "$REPO_ROOT" --worktree "$WORKTREE_ABS")" || SEED_STATUS=$?
  if [ "$SEED_STATUS" -eq 3 ]; then
    echo "Worktree bootstrap halted: low disk space (see d3nexus worktree-gc above)." >&2
    exit 3
  elif [ "$SEED_STATUS" -ne 0 ]; then
    echo "Warning: worktree storage seed failed (exit $SEED_STATUS); continuing without seeding." >&2
    _ensure_worktree_hub_bridges_fallback
  else
    _parsed_seeded="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^PYTHON_VENV_SEEDED=//p' | tail -n 1)"
    if [ -n "$_parsed_seeded" ]; then
      PYTHON_VENV_SEEDED="$_parsed_seeded"
    fi
    _parsed_dart_seeded="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^DART_TOOL_SEEDED=//p' | tail -n 1)"
    if [ -n "$_parsed_dart_seeded" ]; then
      DART_TOOL_SEEDED="$_parsed_dart_seeded"
    fi
    PYTHON_SEEDED_PROJECTS="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^PYTHON_SEEDED_PROJECTS=//p' | tail -n 1)"
    NODE_SUBPROJECTS="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^NODE_SUBPROJECTS=//p' | tail -n 1)"
    if [ "$PYTHON_VENV_SEEDED" = "1" ]; then
      echo "CoW-seeded Python .venv for: $PYTHON_SEEDED_PROJECTS"
    fi
    _codegen_seeded="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^CODEGEN_SEEDED_FILES=//p' | tail -n 1)"
    _codegen_stale="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^CODEGEN_STALE_PACKAGES=//p' | tail -n 1)"
    if [ -n "$_codegen_seeded" ]; then
      echo "Seeded $_codegen_seeded Dart codegen files from the main checkout${_codegen_stale:+ (stale, regenerate: $_codegen_stale)}"
    fi
    _codegen_fresh="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^CODEGEN_BASE_FRESH=//p' | tail -n 1)"
    if [ "$_codegen_fresh" = "0" ]; then
      echo "Warning: the main checkout's generated code has no warm stamp for its HEAD, so seeded" >&2
      echo "codegen files may be stale. Refresh it with:" >&2
      echo "  python3 $KIT_ROOT/scripts/_worktree_storage.py warm-base --repo-root $REPO_ROOT --stack dart" >&2
    fi
    _warm_sweep_warning="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^WARM_SWEEP_WARNING=//p' | tail -n 1)"
    if [ -n "$_warm_sweep_warning" ]; then
      echo "Warning: Rust base warm sweep was skipped ($_warm_sweep_warning)." >&2
    fi
  fi
else
  _ensure_worktree_hub_bridges_fallback
fi
export PYTHON_SEEDED_PROJECTS
export STORAGE_ENGINE_DIR="$KIT_ROOT/scripts"

BOOTSTRAPPED=0

HAS_ROOT_PYTHON=0
if [ -f "$WORKTREE_PATH/pyproject.toml" ] || [ -f "$WORKTREE_PATH/requirements.txt" ]; then
  HAS_ROOT_PYTHON=1
fi

if [ "$HAS_ROOT_PYTHON" -eq 1 ] || _has_manifest_python_bootstrap; then
  echo "Detected Python project in worktree..."
  EXECUTED_CUSTOM_BOOTSTRAP=0
  if [ -f "$WORKTREE_PATH/.agents/quality/python-quality.json" ]; then
    STATUS=0
    python3 -c '
import json, os, subprocess, sys
from pathlib import Path

worktree_path = sys.argv[1]
manifest_path = os.path.join(worktree_path, ".agents", "quality", "python-quality.json")
seeded = {
    item.strip()
    for item in os.environ.get("PYTHON_SEEDED_PROJECTS", "").split(",")
    if item.strip()
}
parse_uv_command = None
engine_dir = os.environ.get("STORAGE_ENGINE_DIR", "")
if engine_dir and Path(engine_dir, "_worktree_storage.py").is_file():
    sys.path.insert(0, engine_dir)
    try:
        from _worktree_storage import parse_uv_command as _parse_uv
        parse_uv_command = _parse_uv
    except Exception:
        parse_uv_command = None

try:
    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bootstrap = data.get("bootstrap")
    if bootstrap is not None:
        if not isinstance(bootstrap, list) or len(bootstrap) == 0:
            print("Error: bootstrap must be a non-empty list of command arrays", file=sys.stderr)
            sys.exit(2)
        for cmd in bootstrap:
            if not isinstance(cmd, list) or not all(isinstance(x, str) for x in cmd):
                print(f"Error: invalid bootstrap command format: {cmd}", file=sys.stderr)
                sys.exit(2)
            if parse_uv_command is not None:
                parsed = parse_uv_command(cmd)
                if parsed.subcommand == "sync" and parsed.project_subdir in seeded:
                    check_cmd = [*cmd, "--check"]
                    check_res = subprocess.run(check_cmd, cwd=worktree_path, check=False)
                    if check_res.returncode == 0:
                        print(f"Verified CoW-seeded .venv (skipped sync): {cmd}")
                        continue
            print(f"Running configured bootstrap command: {cmd}")
            subprocess.run(cmd, cwd=worktree_path, check=True)
        sys.exit(0)
    sys.exit(1)
except subprocess.CalledProcessError as err:
    print(f"Error: configured bootstrap command failed: {err}", file=sys.stderr)
    sys.exit(2)
except Exception:
    sys.exit(1)
' "$WORKTREE_PATH" || STATUS=$?
    if [ "$STATUS" -eq 0 ]; then
      EXECUTED_CUSTOM_BOOTSTRAP=1
    elif [ "$STATUS" -eq 2 ]; then
      echo "Configured bootstrap failed. Aborting worktree bootstrap." >&2
      exit 1
    fi
  fi

  if [ "$HAS_ROOT_PYTHON" -eq 1 ] && [ "$EXECUTED_CUSTOM_BOOTSTRAP" -eq 0 ]; then
    if command -v uv &>/dev/null; then
      UV_SYNC_ARGS=()
      if [ -f "$WORKTREE_PATH/pyproject.toml" ] && command -v python3 &>/dev/null; then
        UV_SYNC_RAW="$(python3 -c '
import sys
try:
    import tomllib
    with open(sys.argv[1], "rb") as f:
        data = tomllib.load(f)
except Exception:
    sys.exit(0)
project = data.get("project")
if isinstance(project, dict):
    opt_deps = project.get("optional-dependencies")
    if isinstance(opt_deps, dict) and opt_deps:
        print("--all-extras")
dep_groups = data.get("dependency-groups")
if isinstance(dep_groups, dict) and "dev" in dep_groups:
    print("--group")
    print("dev")
' "$WORKTREE_PATH/pyproject.toml" 2>/dev/null || true)"
        while IFS= read -r _uv_flag; do
          if [ -n "$_uv_flag" ]; then
            UV_SYNC_ARGS+=("$_uv_flag")
          fi
        done <<< "$UV_SYNC_RAW"
      fi
      NEED_UV_SYNC=1
      if _csv_contains "$PYTHON_SEEDED_PROJECTS" "."; then
        if [ "${#UV_SYNC_ARGS[@]}" -gt 0 ]; then
          if (cd "$WORKTREE_PATH" && uv sync "${UV_SYNC_ARGS[@]}" --check); then
            echo "Verified CoW-seeded .venv (skipped uv sync ${UV_SYNC_ARGS[*]})."
            NEED_UV_SYNC=0
          fi
        else
          if (cd "$WORKTREE_PATH" && uv sync --check); then
            echo "Verified CoW-seeded .venv (skipped uv sync)."
            NEED_UV_SYNC=0
          fi
        fi
      fi
      if [ "$NEED_UV_SYNC" -eq 1 ]; then
        if [ "${#UV_SYNC_ARGS[@]}" -gt 0 ]; then
          echo "Running uv sync ${UV_SYNC_ARGS[*]} (fast dependency sync)..."
          (cd "$WORKTREE_PATH" && uv sync "${UV_SYNC_ARGS[@]}")
        else
          echo "Running uv sync (fast dependency sync)..."
          (cd "$WORKTREE_PATH" && uv sync)
        fi
      fi
    elif command -v poetry &>/dev/null && [ -f "$WORKTREE_PATH/poetry.lock" ]; then
      echo "Running poetry install..."
      (cd "$WORKTREE_PATH" && poetry install)
    elif [ -f "$WORKTREE_PATH/requirements.txt" ]; then
      echo "Running pip install -r requirements.txt..."
      (cd "$WORKTREE_PATH" && pip install -r requirements.txt)
    fi
  fi
  BOOTSTRAPPED=1
fi

if [ -f "$WORKTREE_PATH/Cargo.toml" ] && [ ! -f "$WORKTREE_PATH/pubspec.yaml" ]; then
  echo "Detected Rust project in worktree..."
  echo "Running cargo check --workspace (warm up compilation cache)..."
  (cd "$WORKTREE_PATH" && cargo check --workspace)
  BOOTSTRAPPED=1
fi

WEB_TARGETS=()
if [ -f "$WORKTREE_PATH/package.json" ] && [ ! -f "$WORKTREE_PATH/pubspec.yaml" ]; then
  WEB_TARGETS+=(".")
fi
if [ -n "$NODE_SUBPROJECTS" ]; then
  _rest_node="$NODE_SUBPROJECTS"
  while [ -n "$_rest_node" ]; do
    if [[ "$_rest_node" == *,* ]]; then
      _node_sub="${_rest_node%%,*}"
      _rest_node="${_rest_node#*,}"
    else
      _node_sub="$_rest_node"
      _rest_node=""
    fi
    if [ -n "$_node_sub" ] && [ "$_node_sub" != "." ] && [ -f "$WORKTREE_PATH/$_node_sub/package.json" ]; then
      WEB_TARGETS+=("$_node_sub")
    fi
  done
fi

if [ "${#WEB_TARGETS[@]}" -gt 0 ]; then
  echo "Detected Web project in worktree..."
  for _web_target in "${WEB_TARGETS[@]}"; do
    if [ "$_web_target" = "." ]; then
      if command -v pnpm &>/dev/null && [ -f "$WORKTREE_PATH/pnpm-lock.yaml" ]; then
        echo "Running pnpm install..."
        (cd "$WORKTREE_PATH" && pnpm install)
        BOOTSTRAPPED=1
      elif command -v npm &>/dev/null; then
        echo "Running npm install..."
        (cd "$WORKTREE_PATH" && npm install)
        BOOTSTRAPPED=1
      fi
    else
      if command -v pnpm &>/dev/null && [ -f "$WORKTREE_PATH/$_web_target/pnpm-lock.yaml" ]; then
        echo "Running pnpm --dir $_web_target install..."
        (cd "$WORKTREE_PATH" && pnpm --dir "$_web_target" install)
        BOOTSTRAPPED=1
      elif command -v npm &>/dev/null; then
        echo "Running npm --prefix $_web_target install..."
        (cd "$WORKTREE_PATH" && npm --prefix "$_web_target" install)
        BOOTSTRAPPED=1
      fi
    fi
  done
fi

has_mobile_markers() {
  [ -f "$WORKTREE_PATH/pubspec.yaml" ] || [ -f "$WORKTREE_PATH/melos.yaml" ] || \
  [ -f "$WORKTREE_PATH/Project.swift" ] || [ -f "$WORKTREE_PATH/Workspace.swift" ] || \
  [ -f "$WORKTREE_PATH/Tuist.swift" ] || [ -f "$WORKTREE_PATH/settings.gradle.kts" ] || \
  [ -f "$WORKTREE_PATH/settings.gradle" ] || [ -f "$WORKTREE_PATH/build.gradle.kts" ]
}

if [ "$BOOTSTRAPPED" -eq 1 ] && ! has_mobile_markers; then
  _restore_ide_title_before_exit
  echo "Worktree bootstrap complete at $WORKTREE_PATH"
  exit 0
fi

if [ ! -d "$REPO_ROOT/secureFiles" ]; then
  echo "secureFiles/ not found at $REPO_ROOT/secureFiles" >&2
  echo "secureFiles/ is gitignored, so it exists only where it was populated by hand --" >&2
  echo "no worktree ever gets it from 'git worktree add'. Either the main checkout at" >&2
  echo "$REPO_ROOT never had it set up, or this is not the checkout you expected." >&2
  echo "Populate $REPO_ROOT/secureFiles (the check_secure_files skill documents what it" >&2
  echo "must contain), then re-run this script." >&2
  exit 1
fi

if [ ! -e "$WORKTREE_PATH/secureFiles" ]; then
  echo "Copying secureFiles/ into worktree (untracked, so 'git worktree add' does not bring it along)..."
  mkdir -p "$WORKTREE_PATH/secureFiles"
  cp -R "$REPO_ROOT/secureFiles/." "$WORKTREE_PATH/secureFiles/"
fi

echo "Placing platform config via copy_secure_configurations..."
# copy_secure_configurations exits 0 even when files are missing -- it only
# prints "⚠️  Missing ..." per file. Capture its output and fail loudly on
# any warning, otherwise this script would report success for a worktree
# that cannot actually build.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COPY_SECURE_SCRIPT=""
if [ -f "$WORKTREE_PATH/.agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh" ]; then
  COPY_SECURE_SCRIPT="$WORKTREE_PATH/.agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh"
elif [ -f "$SCRIPT_DIR/../../../copy_secure_configurations/resources/scripts/copy_secure_files.sh" ]; then
  COPY_SECURE_SCRIPT="$SCRIPT_DIR/../../../copy_secure_configurations/resources/scripts/copy_secure_files.sh"
else
  echo "copy_secure_files.sh not found in worktree or plugin directory" >&2
  exit 1
fi

SECURE_CONFIG_STATUS=0
SECURE_CONFIG_OUTPUT="$(cd "$WORKTREE_PATH" && sh "$COPY_SECURE_SCRIPT" 2>&1)" || SECURE_CONFIG_STATUS=$?
echo "$SECURE_CONFIG_OUTPUT"
if [ "$SECURE_CONFIG_STATUS" -ne 0 ]; then
  echo "copy_secure_configurations failed (exit $SECURE_CONFIG_STATUS)." >&2
  exit 1
fi
if grep -q "⚠️" <<<"$SECURE_CONFIG_OUTPUT"; then
  echo "" >&2
  echo "copy_secure_configurations reported missing files (⚠️ above)." >&2
  echo "The worktree would be only partially configured and builds for the affected" >&2
  echo "flavors would fail. Fix $REPO_ROOT/secureFiles, delete" >&2
  echo "$WORKTREE_PATH/secureFiles, and re-run this script." >&2
  exit 1
fi

USE_FVM=0
if [ -f "$WORKTREE_PATH/.fvmrc" ]; then
  if command -v fvm &>/dev/null; then
    USE_FVM=1
  else
    echo "Warning: .fvmrc found in worktree but 'fvm' is not on PATH; falling back to PATH tools." >&2
  fi
fi

if [ "$DART_TOOL_SEEDED" = "1" ] && [ -f "$WORKTREE_PATH/.dart_tool/package_config.json" ] && ! _melos_has_bootstrap_hooks; then
  echo "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
elif [ -f "$WORKTREE_PATH/melos.yaml" ]; then
  if [ "$USE_FVM" -eq 1 ]; then
    echo "Running fvm dart run melos bootstrap (fast: ~/.pub-cache is global and already warm)..."
    (cd "$WORKTREE_PATH" && fvm dart run melos bootstrap)
  else
    echo "Running melos bootstrap (fast: ~/.pub-cache is global and already warm)..."
    (cd "$WORKTREE_PATH" && melos bootstrap)
  fi
else
  if [ "$USE_FVM" -eq 1 ]; then
    echo "Running fvm flutter pub get (fast: ~/.pub-cache is global and already warm)..."
    (cd "$WORKTREE_PATH" && fvm flutter pub get)
  else
    echo "Running flutter pub get (fast: ~/.pub-cache is global and already warm)..."
    (cd "$WORKTREE_PATH" && flutter pub get)
  fi
fi

if [ -f "$WORKTREE_PATH/scripts/ensure_bindings_flutter.sh" ]; then
  echo "Ensuring Flutter host FFI bindings via scripts/ensure_bindings_flutter.sh..."
  FFI_BINDINGS_STATUS=0
  (cd "$WORKTREE_PATH" && bash ./scripts/ensure_bindings_flutter.sh) || FFI_BINDINGS_STATUS=$?
  if [ "$FFI_BINDINGS_STATUS" -ne 0 ]; then
    echo "Error: scripts/ensure_bindings_flutter.sh failed (exit $FFI_BINDINGS_STATUS)." >&2
    _restore_ide_title_before_exit
    exit "$FFI_BINDINGS_STATUS"
  fi
fi

_restore_ide_title_before_exit
echo "Worktree bootstrap complete at $WORKTREE_PATH"
echo "Note: no 'pod install' needed (Swift Package Manager, not CocoaPods)."
echo "The first iOS build here will resolve SPM packages automatically (one-time cost)."
