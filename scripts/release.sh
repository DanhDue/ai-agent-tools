#!/usr/bin/env bash
# Publish edited skills so installed machines pick them up.
#
#   scripts/release.sh                 # bump patch (1.0.1 -> 1.0.2) and push
#   scripts/release.sh 1.1.0           # set an explicit version and push
#   scripts/release.sh --local-only    # bump patch, commit/tag locally, skip push, sync clones
#   scripts/release.sh 1.1.0 --local-only
#
# Add a dated CHANGELOG.md entry for the target version before running this script.
# All runtime manifests share the version used by installed plugin caches.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

LOCAL_ONLY=0
EXPLICIT_VERSION=""
while [ $# -gt 0 ]; do
  case "$1" in
    --local-only)
      LOCAL_ONLY=1
      ;;
    -*)
      echo "error: unknown flag: $1" >&2
      exit 2
      ;;
    *)
      if [ -n "$EXPLICIT_VERSION" ]; then
        echo "error: unexpected argument: $1" >&2
        exit 2
      fi
      EXPLICIT_VERSION="$1"
      ;;
  esac
  shift
done

CURRENT=$(python3 -c "import json;print(json.load(open('.claude-plugin/plugin.json'))['version'])")

if [ -n "$EXPLICIT_VERSION" ]; then
  NEW="$EXPLICIT_VERSION"
else
  NEW=$(python3 -c 'import sys; major, minor, patch = sys.argv[1].split("."); print(f"{major}.{minor}.{int(patch)+1}")' "$CURRENT")
fi

python3 - "$CURRENT" "$NEW" <<'PY'
import pathlib, re, sys
current, new = sys.argv[1:]
if not re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', new):
    sys.exit("error: release version must be MAJOR.MINOR.PATCH")
if tuple(map(int, new.split('.'))) <= tuple(map(int, current.split('.'))):
    sys.exit(f"error: release version must be newer than {current}")
notes = pathlib.Path('CHANGELOG.md').read_text()
if not re.search(r'^## ' + re.escape(new) + r' — \d{4}-\d{2}-\d{2}\n\n\S', notes, re.M):
    sys.exit(f"error: add dated release notes for {new} to CHANGELOG.md first")
PY

if [ "$(git branch --show-current)" != main ]; then
  echo "error: release from main so the verified commit is the one pushed" >&2
  exit 1
fi

echo "== 1. Verify =="
bash scripts/verify.sh

echo
echo "== 2. Bump $CURRENT -> $NEW =="
python3 - "$NEW" <<'PY'
import json, pathlib, sys
new = sys.argv[1]
for filename in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
    p = pathlib.Path(filename); d = json.loads(p.read_text())
    d["version"] = new; p.write_text(json.dumps(d, indent=2) + "\n")
p = pathlib.Path(".claude-plugin/marketplace.json"); d = json.loads(p.read_text())
for plugin in d["plugins"]:
    if plugin["name"] == "d3nexus":
        plugin["version"] = new
p.write_text(json.dumps(d, indent=2) + "\n")
print(f"  all plugin manifests and Claude marketplace -> {new}")
PY
bash scripts/verify.sh

echo
if [ "$LOCAL_ONLY" -eq 1 ]; then
  echo "== 3. Commit and tag (local-only) =="
else
  echo "== 3. Commit and push =="
fi
RELEASE_PATHS=(
  plugin.json
  .claude-plugin/plugin.json
  .claude-plugin/marketplace.json
  .codex-plugin/plugin.json
  CHANGELOG.md
)
if [ -n "$(git status --porcelain -- RELEASE_NOTES.md)" ]; then
  RELEASE_PATHS+=(RELEASE_NOTES.md)
fi
git add -- "${RELEASE_PATHS[@]}"
if git diff --cached --quiet -- "${RELEASE_PATHS[@]}"; then
  echo "  nothing to commit"
else
  git commit -q -m "[RELEASE] Release $NEW" -m "- Publish the changes documented in CHANGELOG.md and RELEASE_NOTES.md
- Synchronize plugin manifests at $NEW" --only -- "${RELEASE_PATHS[@]}"
  git tag -a -f "v$NEW" -m "[RELEASE] Release $NEW"
  git tag -a -f "d3nexus--v$NEW" -m "[RELEASE] Release $NEW"
  echo "  committed and tagged Release $NEW"
fi
if [ "$LOCAL_ONLY" -eq 1 ]; then
  echo "  skipped git push (--local-only)"
else
  git push -q origin main "v$NEW" "d3nexus--v$NEW"
  echo "  pushed main and tags"
fi

echo
echo "== 4. Refresh this machine =="
if [ "$LOCAL_ONLY" -eq 1 ]; then
  echo "  skipped claude marketplace update (--local-only; run 'claude plugin marketplace update danhdue-agent-tools' after pushing)"
elif command -v claude >/dev/null 2>&1; then
  claude plugin marketplace update danhdue-agent-tools 2>/dev/null || true
  claude plugin update d3nexus@danhdue-agent-tools 2>/dev/null || true
fi

REAL_HOME_DIR="${REAL_HOME:-${HOME%%/antigravity_homes/*}}"

python3 - "$REAL_HOME_DIR" "$LOCAL_ONLY" "$PWD" <<'PY'
import glob, os, subprocess, sys

real_home = sys.argv[1]
local_only = sys.argv[2] == "1"
repo_dir = sys.argv[3]
repo_real = os.path.realpath(repo_dir)


def _sync_clone(real: str, label: str) -> None:
    if not os.path.isdir(os.path.join(real, ".git")):
        return
    if real == repo_real:
        return
    print(f"  pulling updates into {label}: {real}")
    if local_only:
        subprocess.run(["git", "-C", real, "fetch", "-q", repo_dir, "main"], check=False)
        subprocess.run(["git", "-C", real, "reset", "-q", "--hard", "FETCH_HEAD"], check=False)
    else:
        subprocess.run(["git", "-C", real, "fetch", "-q", "origin", "main"], check=False)
        subprocess.run(["git", "-C", real, "reset", "-q", "--hard", "origin/main"], check=False)


paths = [
    os.path.expanduser("~/.gemini/config/plugins/d3nexus"),
    os.path.join(real_home, ".gemini/config/plugins/d3nexus"),
    *glob.glob(os.path.join(real_home, "antigravity_homes/*/.gemini/config/plugins/d3nexus")),
]

seen = set()
for p in paths:
    if not os.path.exists(p):
        continue
    real = os.path.realpath(p)
    if real in seen:
        continue
    seen.add(real)
    _sync_clone(real, "unique target")

codex_paths = [
    os.path.expanduser("~/.codex/.tmp/marketplaces/danhdue-agent-tools"),
    os.path.join(real_home, ".codex/.tmp/marketplaces/danhdue-agent-tools"),
    *glob.glob(os.path.join(real_home, "antigravity_homes/*/.codex/.tmp/marketplaces/danhdue-agent-tools")),
]
seen_codex = set()
for p in codex_paths:
    if not os.path.exists(p):
        continue
    real = os.path.realpath(p)
    if real in seen_codex:
        continue
    seen_codex.add(real)
    _sync_clone(real, "codex marketplace")
PY

if [ "$LOCAL_ONLY" -eq 1 ]; then
  echo "  skipped codex plugin add (--local-only; run 'codex plugin add d3nexus@danhdue-agent-tools' after pushing)"
  echo "  skipped kiro-cli power install (--local-only; run 'kiro-cli powers install .' manually if needed)"
else
  if command -v codex >/dev/null 2>&1; then
    echo "  updating codex plugin"
    seen_homes=""
    for h in "$REAL_HOME_DIR" "$HOME"; do
      case " $seen_homes " in *" $h "*) continue ;; esac
      seen_homes="$seen_homes $h"
      if [ -d "$h/.codex" ]; then
        HOME="$h" codex plugin add d3nexus@danhdue-agent-tools 2>/dev/null || true
      fi
    done
  fi

  if command -v kiro-cli >/dev/null 2>&1; then
    echo "  updating kiro-cli power"
    seen_homes=""
    for h in "$REAL_HOME_DIR" "$HOME"; do
      case " $seen_homes " in *" $h "*) continue ;; esac
      seen_homes="$seen_homes $h"
      if [ -d "$h/.kiro" ]; then
        HOME="$h" kiro-cli powers install . 2>/dev/null || true
      fi
    done
  fi
fi

echo
echo "Done. Restart the session (or reload the IDE window) to load $NEW."
echo "On any other machine, run only step 4."
echo "For Codex, refresh the registered marketplace and reinstall:"
echo "  codex plugin marketplace upgrade danhdue-agent-tools"
echo "  codex plugin add d3nexus@danhdue-agent-tools"
echo "For Kiro CLI, reinstall or update power:"
echo "  kiro-cli powers install https://github.com/DanhDue/ai-agent-tools.git"
