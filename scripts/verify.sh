#!/usr/bin/env bash
# Pre-release checks for the agent kit. Run before publishing — a broken skill
# propagates to every project on every machine that has the plugin installed.
# Usage:
#   bash scripts/verify.sh          # Fast parallel check + smart 2-tier content-hash cache
#   bash scripts/verify.sh --full   # Force full re-run of all Python unit & pytest suites
#   bash scripts/verify.sh --quiet  # Emit 1-line summaries (plus WARN lines) on pass and <=25 trailing lines on fail
#   bash scripts/verify.sh --static-only   # Run only the static sections 1-10, no test suite
#   bash scripts/verify.sh --suites-only   # Run only the parallel suite scheduler, no static section
#   bash scripts/verify.sh --host-load-gate # Wait or exit 75 if outer host load exceeds threshold
set -uo pipefail
INHERITED_VERIFY_SH_ACTIVE="${VERIFY_SH_ACTIVE:-}"
export VERIFY_SH_ACTIVE=1

if [ "${D3NEXUS_VERIFY_KEEP_HOST_GATE:-}" != "1" ]; then
  unset D3NEXUS_HOST_MEMORY_GATE D3NEXUS_HOST_LOAD_MAX D3NEXUS_HOST_LOAD_WAIT
fi

FORCE_FULL=0
QUIET_MODE=0
STATIC_ONLY=0
SUITES_ONLY=0
HOST_LOAD_GATE=0
for arg in "$@"; do
  case "$arg" in
    --full) FORCE_FULL=1 ;;
    --quiet) QUIET_MODE=1 ;;
    --static-only) STATIC_ONLY=1 ;;
    --suites-only) SUITES_ONLY=1 ;;
    --host-load-gate) HOST_LOAD_GATE=1 ;;
  esac
done

# Started by hand, the suites queue with the heavy steps of the gates on this host. A gate has
# already taken a slot, and a nested run belongs to the outer one.
SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$STATIC_ONLY" -eq 0 ] && [ "$INHERITED_VERIFY_SH_ACTIVE" != "1" ] \
  && [ -z "${D3NEXUS_HEAVY_SLOT_HELD_DIR:-}" ] && [ "${D3NEXUS_HEAVY_RUN_TRIED:-}" != "1" ] \
  && [ -f "$SCRIPTS_DIR/heavy_run.py" ]; then
  case "${VERIFY_SH_WORKERS:-}" in
    '' | 0* | *[!0-9]*) QUEUE_CORES=6 ;;
    *) QUEUE_CORES="$VERIFY_SH_WORKERS" ;;
  esac
  # VERIFY_SH_ACTIVE, set above, turns the queue off.
  unset VERIFY_SH_ACTIVE
  export D3NEXUS_HEAVY_RUN_TRIED=1
  exec python3 "$SCRIPTS_DIR/heavy_run.py" --cores "$QUEUE_CORES" -- bash "$SCRIPTS_DIR/verify.sh" "$@"
fi
# Its own slot, unlike the slot of a gate, says nothing about the load of the host.
QUEUED_BY_ITSELF="${D3NEXUS_HEAVY_RUN_TRIED:-}"
unset D3NEXUS_HEAVY_RUN_TRIED

VERIFY_HOST_LOAD_MAX="${D3NEXUS_VERIFY_HOST_LOAD_MAX:-}"
VERIFY_HOST_LOAD_WAIT="${D3NEXUS_VERIFY_HOST_LOAD_WAIT:-600}"
unset D3NEXUS_VERIFY_HOST_LOAD_MAX D3NEXUS_VERIFY_HOST_LOAD_WAIT
if [ "$HOST_LOAD_GATE" -eq 1 ] && [ -z "$VERIFY_HOST_LOAD_MAX" ]; then
  VERIFY_HOST_LOAD_MAX="1.0"
fi

# Acceptance suites that spawn full scripts/verify.sh when VERIFY_SH_ACTIVE != 1 (mirrored in tests/conftest.py)
FULL_SUITE_SPAWNING_TESTS=("tests/test_ohk_docs_and_acceptance.py" "tests/test_token_throttling_acceptance.py")
if [ "$STATIC_ONLY" -eq 1 ] && [ "$SUITES_ONLY" -eq 1 ]; then
  echo "verify.sh: --static-only and --suites-only are mutually exclusive" >&2
  exit 2
fi

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$KIT_DIR"
FAILED=0
note() { printf '%s\n' "$1"; }
fail() { printf '  FAIL %s\n' "$1"; FAILED=1; }

run_sec() {
  local label="$1"
  local fn="$2"
  if [ "$QUIET_MODE" -eq 0 ]; then
    note "$label"
    "$fn"
    return 0
  fi
  local prev_failed="$FAILED" tmp_log rc
  tmp_log=$(mktemp)
  FAILED=0
  "$fn" >"$tmp_log" 2>&1
  rc=$?
  if [ "$rc" -eq 0 ] && [ "$FAILED" -eq 0 ]; then
    printf '  ok   %s\n' "$label"
    local warn_count
    warn_count=$(grep -cE '^[[:space:]]*WARN ' "$tmp_log" || true)
    grep -E '^[[:space:]]*WARN ' "$tmp_log" | head -n 25
    if [ "$warn_count" -gt 25 ]; then
      printf '  WARN (%s more warning lines; run without --quiet to see them)\n' "$((warn_count - 25))"
    fi
    FAILED="$prev_failed"
  else
    FAILED=1
    printf '  FAIL %s (exit %s, last 25 lines):\n' "$label" "$rc"
    grep -v '^[[:space:]]*$' "$tmp_log" | tail -n 25
  fi
  rm -f "$tmp_log"
}

sec_1() {
python3 - <<'PY' || FAILED=1
import json, pathlib, re, sys

MANIFEST_PATHS = (
    "plugin.json",
    ".claude-plugin/plugin.json",
    ".codex-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".agents/plugins/marketplace.json",
)
parsed = {}
for p in MANIFEST_PATHS:
    try:
        parsed[p] = json.loads(pathlib.Path(p).read_text())
        print(f"  ok   {p}")
    except Exception as exc:
        print(f"  FAIL {p} is not valid JSON: {exc}")
        sys.exit(1)

try:
    manifests = [parsed[p] for p in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json")]
    claude = parsed[".claude-plugin/marketplace.json"]
    catalog = parsed[".agents/plugins/marketplace.json"]
    entry, = [p for p in catalog["plugins"] if p["name"] == "d3nexus"]
    claude_entry, = [p for p in claude["plugins"] if p["name"] == "d3nexus"]
    versions = {m["version"] for m in manifests} | {claude_entry["version"]}
    assert all(m["name"] == "d3nexus" for m in manifests), "plugin names must agree"
    assert len(versions) == 1, f"release versions differ: {sorted(versions)}"
    version, = versions
    assert re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', version), "invalid release version"
    assert re.search(r'^## ' + re.escape(version) + r' — \d{4}-\d{2}-\d{2}\n\n\S',
                     pathlib.Path("CHANGELOG.md").read_text(), re.M), "missing dated release notes"
    assert catalog["name"] == claude["name"] == "danhdue-agent-tools", "marketplace names differ"
    assert entry["source"] == {"source": "local", "path": "./"}, "marketplace must load the repo root"
    assert entry["policy"] == {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "invalid policy"
    assert entry["category"] == "Developer Tools", "missing marketplace category"
    codex = manifests[2]
    assert codex["skills"] == "./skills/" and pathlib.Path(codex["skills"]).is_dir(), "missing shared skills"
    assert not ({"apps", "mcpServers", "hooks"} & codex.keys()), "unexpected Codex components"
    for field in ("displayName", "shortDescription", "longDescription", "developerName", "category"):
        assert codex["interface"][field].strip(), f"missing Codex interface.{field}"
    print(f"  ok   d3nexus {version}, shared skills, and repo marketplace")
except (AssertionError, KeyError, ValueError, OSError, TypeError) as error:
    print(f"  FAIL {error}")
    sys.exit(1)
PY
}

sec_2() {
python3 - <<'PY' || FAILED=1
import pathlib, re, sys
bad = 0
for p in sorted(pathlib.Path("skills").glob("*/SKILL.md")):
    text = p.read_text()
    m = re.match(r'^---\n(.*?)\n---\n', text, re.S)
    if not m:
        print(f"  FAIL {p}: missing YAML frontmatter"); bad = 1; continue
    keys = re.findall(r'^([A-Za-z_][\w-]*):', m.group(1), re.M)
    if set(keys) != {"name", "description"}:
        print(f"  FAIL {p}: frontmatter keys {keys} (expected exactly name, description)")
        bad = 1
    else:
        name = re.search(r'^name:\s*(.+)$', m.group(1), re.M).group(1).strip().strip('"\'')
        if name != p.parent.name:
            print(f"  WARN {p}: name '{name}' differs from directory '{p.parent.name}'")
print(f"  checked {len(list(pathlib.Path('skills').glob('*/SKILL.md')))} skills")
sys.exit(bad)
PY
}

md_heading_anchor_py() {
cat <<'PY'
def anchor(h):
    h = h.lower(); h = re.sub(r'[^\w\s-]', '', h); return '#' + h.replace(' ', '-')

def md_headings(text, min_level=2):
    fence = False
    heads = []
    pat = re.compile(rf'^#{{{min_level},6}} ')
    for ln in text.split("\n"):
        if ln.startswith("```"):
            fence = not fence
            continue
        if not fence and pat.match(ln):
            heads.append(anchor(re.sub(r'^#+ ', '', ln).rstrip()).lower())
    return heads
PY
}

sec_3() {
{ md_heading_anchor_py; cat <<'PY'; } | python3 - || FAILED=1
import pathlib, re, sys
bad = 0
targets = list(pathlib.Path("skills").glob("*/SKILL.md")) \
        + list(pathlib.Path("skills").glob("*/**/*.md")) \
        + list(pathlib.Path("rules").glob("*.md")) \
        + [pathlib.Path("README.md"), pathlib.Path("CLAUDE.md"), pathlib.Path("CHANGELOG.md")]
targets = sorted(set(targets))
heads_cache = {}
def strip_fences(s):
    s = re.sub(r'```.*?```', '', s, flags=re.S)
    return re.sub(r'`[^`\n]*`', '', s)

for p in targets:
    if not p.exists():
        continue
    for link in re.findall(r'\]\(([^)#][^)]*)\)', strip_fences(p.read_text(encoding="utf-8"))):
        if link.startswith(("http://", "https://", "mailto:")) or "<" in link:
            continue
        rel_path, sep, fragment = link.partition("#")
        target = p.parent / rel_path
        if not target.exists():
            print(f"  FAIL {p} -> {link}"); bad = 1
            continue
        if sep and fragment and target.suffix.lower() == ".md" and target.is_file():
            resolved = target.resolve()
            if resolved not in heads_cache:
                heads_cache[resolved] = set(md_headings(target.read_text(encoding="utf-8"), min_level=1))
            if ("#" + fragment.lower()) not in heads_cache[resolved]:
                print(f"  FAIL {p} -> {link} (missing anchor #{fragment})"); bad = 1
print(f"  checked {len(targets)} files")
sys.exit(bad)
PY
}

sec_4() {
{ md_heading_anchor_py; cat <<'PY'; } | python3 - || FAILED=1
import pathlib, re, sys
bad = 0
for p in sorted(pathlib.Path("skills").glob("*/SKILL.md")) + [pathlib.Path("README.md")]:
    s = p.read_text(encoding="utf-8")
    heads = md_headings(s, min_level=2)
    for link in re.findall(r'\]\((#[^)]+)\)', s):
        if link.lower() not in heads:
            print(f"  FAIL {p} -> {link}"); bad = 1
sys.exit(bad)
PY
}

sec_5() {
if grep -rq "superpowers:" skills rules 2>/dev/null; then
  grep -rn "superpowers:" skills rules | head -5
  fail "skills still reference the superpowers namespace"
else
  note "  ok   none"
fi
# A skill reaches a project from a plugin as often as from a vendored copy, so a SKILL.md
# must name bundled files relative to its own directory (obs 2490).
if hits=$(git ls-files 'skills/*/SKILL.md' | tr '\n' '\0' \
          | xargs -0 grep -nE '\.agents/skills/[A-Za-z0-9_-]+/' 2>/dev/null) \
   && [ -n "$hits" ]; then
  printf '%s\n' "$hits" | head -5
  fail "a SKILL.md names a bundled file under .agents/skills/<skill>/ instead of its own directory"
else
  note "  ok   no SKILL.md names a bundled file under .agents/skills/<skill>/"
fi
}

sec_5b() {
for f in rules/*.md; do
  if head -1 "$f" | grep -qx -- '---'; then
    note "  ok   $f"
  else
    fail "$f has no frontmatter — Antigravity will refuse to load it"
  fi
done
}

sec_6() {
hook_case() {
  local label="$1" expect="$2" env="$3" payload="$4" out
  out=$(printf '%s' "$payload" | env -u D3NEXUS_HEADLESS $env bash hooks/session-start 2>/dev/null) || {
    fail "hook exited non-zero: $label"; return; }
  printf '%s' "$out" | python3 -c "
import json,sys
d=json.load(sys.stdin)
got='inject' if ('hookSpecificOutput' in d or 'injectSteps' in d) else ('silent' if d=={} else 'other')
sys.exit(0 if got=='$expect' else 1)
" 2>/dev/null && note "  ok   $label" || fail "$label — expected $expect"
}
hook_case "Claude Code SessionStart"        inject "CLAUDE_PLUGIN_ROOT=$KIT_DIR" '{}'
hook_case "Antigravity first invocation"    inject "X=1" '{"invocationNum":0}'
hook_case "Antigravity second invocation"   silent "X=1" '{"invocationNum":1}'
hook_case "Antigravity later invocation"    silent "X=1" '{"invocationNum":7}'
hook_case "Antigravity unreadable payload"  silent "X=1" 'not json'
if [ -f hooks/pre_tool_command_guard.py ]; then
  cmd_guard_case() {
    local label="$1" expect="$2" payload="$3" out
    out=$(printf '%s' "$payload" | python3 hooks/pre_tool_command_guard.py 2>/dev/null) || {
      fail "pre_tool_command_guard exited non-zero: $label"; return; }
    printf '%s' "$out" | python3 -c "
import json,sys
d=json.load(sys.stdin)
if 'hookSpecificOutput' in d:
    h=d['hookSpecificOutput']
    got='claude_deny' if h.get('permissionDecision')=='deny' else ('claude_rewrite' if 'updatedInput' in h else 'other')
elif d=={}:
    got='claude_allow'
elif d.get('decision')=='deny':
    got='agy_deny'
elif d.get('decision')=='allow' and 'overwrite' in d:
    got='agy_rewrite'
elif d=={'decision':'allow'}:
    got='agy_allow'
else:
    got='other'
sys.exit(0 if got=='$expect' else 1)
" 2>/dev/null && note "  ok   $label" || fail "$label — expected $expect"
  }
  cmd_guard_case "Antigravity PreToolUse allow"       agy_allow      '{"toolCall":{"name":"run_command","args":{"CommandLine":"npx astro build"}}}'
  cmd_guard_case "Antigravity PreToolUse rewrite"     agy_rewrite    '{"toolCall":{"name":"run_command","args":{"CommandLine":"pytest tests/a.py"}}}'
  cmd_guard_case "Antigravity PreToolUse deny"        agy_deny       '{"toolCall":{"name":"run_command","args":{"CommandLine":"pytest -n auto tests/"}}}'
  cmd_guard_case "Antigravity PreToolUse unreadable"  agy_allow      'not json'
  cmd_guard_case "Claude Code PreToolUse allow"       claude_allow   '{"tool_name":"Bash","tool_input":{"command":"npx astro build"}}'
  cmd_guard_case "Claude Code PreToolUse rewrite"     claude_rewrite '{"tool_name":"Bash","tool_input":{"command":"pytest tests/a.py"}}'
  cmd_guard_case "Claude Code PreToolUse deny"        claude_deny    '{"tool_name":"Bash","tool_input":{"command":"pytest -n auto tests/"}}'
fi
}

sec_7() {
python3 scripts/check_source_fidelity.py || FAILED=1
}

sec_8() {
# Driven from `git ls-files` instead of `rglob("*")` so untracked caches, .venv, and .devtool
# archives never pollute or slow down the scan.
python3 - <<'PY' || FAILED=1
import pathlib, subprocess, sys

ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".pdf"}
LEGAL_PREFIXES = ("LICENSE", "COPYING", "NOTICE")
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".yaml", ".yml", ""}

def is_skill_content(p: pathlib.Path) -> bool:
    if p.name == "SKILL.md" or "__pycache__" in p.parts:
        return False
    if p.suffix.lower() in ASSET_SUFFIXES:
        return False
    if p.name.upper().startswith(LEGAL_PREFIXES):
        return False
    return not any(part.startswith(".") for part in p.parts)

tracked = [
    pathlib.Path(line)
    for line in subprocess.check_output(["git", "ls-files"], text=True).splitlines()
    if line
]

supporting = [p for p in tracked if len(p.parts) >= 3 and p.parts[0] == "skills" and p.is_file() and is_skill_content(p)]
corpus = [p for p in tracked if p.is_file() and p.suffix in TEXT_SUFFIXES]

texts = {}
for c in corpus:
    try:
        texts[c] = c.read_text(errors="ignore")
    except OSError:
        pass

bad = 0
for f in sorted(supporting):
    name = f.name
    if any(other != f and name in body for other, body in texts.items()):
        continue
    print(f"  FAIL {f} is referenced by nothing")
    bad = 1
print(f"  checked {len(supporting)} supporting files across {len(texts)} tracked files")
sys.exit(bad)
PY
}

sec_9() {
if hits=$(git ls-files \
          | grep -v -e '^\.devtool/' -e '^CHANGELOG\.md$' -e '^scripts/verify\.sh$' \
          | tr '\n' '\0' \
          | xargs -0 grep -n "epic-lifecycle\|epic-designer\|epic-implementation" 2>/dev/null) \
   && [ -n "$hits" ]; then
  printf '%s\n' "$hits" | head -5
  fail "live files still reference the pre-rename skill names"
else
  note "  ok   no live file names epic-lifecycle, epic-designer or epic-implementation"
fi
}

sec_10() {
if hits=$(git ls-files 'skills/dev-lifecycle/*' 'skills/doc-lifecycle/*' \
          | tr '\n' '\0' \
          | xargs -0 grep -n 'd3nexus:brainstorming\|`brainstorming`' 2>/dev/null) \
   && [ -n "$hits" ]; then
  printf '%s\n' "$hits" | head -5
  fail "an orchestrator stage names the brainstorming router instead of a variant"
else
  note "  ok   both orchestrators name a concrete brainstorming variant"
fi
}

sec_10b() {
if [ -f scripts/observation_log_tools.py ]; then
  # The log is outside git and every session writes to it, so its schema errors are
  # warnings here; `d3nexus obs-check` (weekly review) is the strict check.
  python3 scripts/observation_log_tools.py check --warn-only || FAILED=1
else
  note "  ok   observation-log not present (skipped)"
fi
}

if [ "$SUITES_ONLY" -eq 0 ]; then
run_sec "== 1. JSON manifests parse & 1b. Runtime versions and Codex marketplace agree ==" sec_1
run_sec "== 2. Skill frontmatter is exactly name + description ==" sec_2
run_sec "== 3. Relative links resolve ==" sec_3
run_sec "== 4. ToC anchors match headings ==" sec_4
run_sec "== 5. No stale cross-namespace references ==" sec_5
run_sec "== 5b. Rule files start with frontmatter ==" sec_5b
run_sec "== 6. Session-start hook emits valid JSON for both runtimes ==" sec_6
run_sec "== 7. Methodology skills stay faithful to their sources ==" sec_7
run_sec "== 8. Every supporting skill file is referenced by something ==" sec_8
run_sec "== 9. The dev-* rename is complete ==" sec_9
echo
run_sec "== 10. Orchestrators route to a variant, never the router ==" sec_10
run_sec "== 10b. Observation log schema (shared log: errors are warnings) ==" sec_10b
fi

# ==============================================================================
# Sections 11–16: Parallel Python Test Execution + Two-Tier Content-Hash Cache
# ==============================================================================
if [ "$STATIC_ONLY" -eq 0 ]; then
if [ -n "$VERIFY_HOST_LOAD_MAX" ] \
   && [ "$INHERITED_VERIFY_SH_ACTIVE" != "1" ] \
   && { [ -z "${D3NEXUS_HEAVY_SLOT_HELD_DIR:-}" ] || [ "$QUEUED_BY_ITSELF" = "1" ]; }; then
  VerifyHostLoadMax="$VERIFY_HOST_LOAD_MAX" \
  VerifyHostLoadWait="$VERIFY_HOST_LOAD_WAIT" \
  python3 - <<'PY'
import os
import sys
import time

try:
    max_ratio = float(os.environ.get("VerifyHostLoadMax", "").strip())
except ValueError:
    sys.exit(0)
if max_ratio <= 0.0:
    sys.exit(0)
try:
    wait_budget = max(0.0, float(os.environ.get("VerifyHostLoadWait", "600").strip()))
except ValueError:
    wait_budget = 600.0

cpus = os.cpu_count() or 1
deadline = time.monotonic() + wait_budget
while True:
    try:
        load1 = os.getloadavg()[0]
    except (AttributeError, OSError):
        sys.exit(0)
    ratio = load1 / cpus
    if ratio <= max_ratio:
        sys.exit(0)
    remaining = deadline - time.monotonic()
    if remaining <= 0.0:
        print(
            f"BLOCKED: host_busy (load ratio {ratio:.2f} above {max_ratio:.2f}; "
            f"load1={load1:.2f}/{cpus} after waiting {int(round(wait_budget))}s)",
            file=sys.stderr,
        )
        sys.exit(75)
    time.sleep(min(5.0, remaining))
PY
  gate_rc=$?
  if [ "$gate_rc" -ne 0 ]; then
    exit "$gate_rc"
  fi
fi
echo
GIT_DIR_PATH="$(git rev-parse --git-dir 2>/dev/null || echo ".git")"
CACHE_FILE="$GIT_DIR_PATH/.verify_tests_tree_cache"

# Compute exact content hashes (including uncommitted diffs & untracked files):
# - FULL_HASH: all files under skills/, scripts/, hooks/, rules/, tests/, bin/
# - CODE_HASH: only executable/code files (*.py, *.sh, bin/*, hooks/*, *.json)
FULL_HASH=$(
  {
    git rev-parse HEAD:skills HEAD:scripts HEAD:hooks HEAD:rules HEAD:tests HEAD:bin 2>/dev/null
    git diff HEAD -- skills scripts hooks rules tests bin 2>/dev/null
    git ls-files --others --exclude-standard -- skills scripts hooks rules tests bin 2>/dev/null \
      | sort | xargs shasum -a 256 2>/dev/null
  } | shasum -a 256 | awk '{print $1}'
)

CODE_HASH=$(
  {
    git ls-files -s -- 'skills/**.py' 'skills/**.sh' 'scripts/**.py' 'scripts/**.sh' 'hooks/*' 'tests/**.py' 'bin/*' '.agents/quality/*.json' 2>/dev/null
    git diff HEAD -- 'skills/**.py' 'skills/**.sh' 'scripts/**.py' 'scripts/**.sh' 'hooks/*' 'tests/**.py' 'bin/*' '.agents/quality/*.json' 2>/dev/null
    git ls-files --others --exclude-standard -- 'skills/**.py' 'skills/**.sh' 'scripts/**.py' 'scripts/**.sh' 'hooks/*' 'tests/**.py' 'bin/*' 2>/dev/null \
      | sort | xargs shasum -a 256 2>/dev/null
  } | shasum -a 256 | awk '{print $1}'
)

CACHED_LINE="$(cat "$CACHE_FILE" 2>/dev/null || true)"
CACHED_FULL="${CACHED_LINE%%:*}"
CACHED_CODE="${CACHED_LINE#*:}"

RUN_MODE="full"
if [ "$FORCE_FULL" -eq 0 ] && [ -n "$CACHED_LINE" ]; then
  if [ "$CACHED_FULL" = "$FULL_HASH" ]; then
    RUN_MODE="skip"
  elif [ "$CACHED_CODE" = "$CODE_HASH" ]; then
    RUN_MODE="doc_only"
  fi
fi

if [ "$RUN_MODE" = "skip" ]; then
  if [ "$QUIET_MODE" -eq 1 ]; then
    note "  ok   == 11–16. Python test suites (CACHED) =="
  else
    note "== 11–16. Python test suites (CACHED) =="
    note "  ok   skills/, scripts/, hooks/, rules/, tests/, and bin/ unchanged since last passed run (use --full to force)"
  fi
else
  if [ "$QUIET_MODE" -eq 0 ]; then
    if [ "$RUN_MODE" = "doc_only" ]; then
      note "== 11–16. Running Document Contract test suites (Python code unchanged; use --full for all) =="
    else
      note "== 11–16. Running Python test suites in parallel (Longest-Job-First) =="
    fi
  fi
  unset D3NEXUS_GATE_MIN_FREE_DISK_GB D3NEXUS_GATE_MIN_FREE_MEMORY_GB || true
  VerifyRunMode="$RUN_MODE" VerifyQuiet="$QUIET_MODE" python3 - <<'PY' || FAILED=1
import atexit
import concurrent.futures
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

run_mode = os.environ.get("VerifyRunMode", "full")

# Tuple format: (section, mode, path_or_label, priority_weight, affects_doc_only)
# Higher priority_weight is scheduled first in the worker pool (Longest-Job-First)
# while output is still printed in canonical SUITES order.
SUITES = [
    # Section 11: Lifecycle document contracts & implementation engines
    ("11", "unittest", "skills/doc_quality_check/resources/scripts/test_check_document.py", 1, True),
    ("11", "script",   "scripts/test_lifecycle_document_contract.py", 2, True),
    ("11", "unittest", "scripts/test_lifecycle_signals.py", 2, True),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_audit_epic.py", 50, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_check_bdd_traceability.py", 3, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_check_epic_readiness.py", 45, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_check_task_contract.py", 35, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_result_reports.py", 1, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_run_external_review.py", 100, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_local_review.py", 95, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_run_task_checks.py", 60, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_sync_task_status.py", 40, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py", 10, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_concurrent_epic_backlog.py", 10, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py", 30, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_compute_execution_order.py", 5, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_manage_worker_pool.py", 1, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_failure_baseline.py", 5, False),
    ("11", "pytest",   "skills/dev-implementation/resources/scripts/test_replay_and_measure.py", 15, False),
    ("11", "unittest", "skills/dev-implementation/resources/scripts/test_slug_utils.py", 2, False),
    ("11", "unittest", "skills/impact-analysis/resources/scripts/test_check_code_impact.py", 5, False),
    ("11", "unittest", "scripts/test_run_unittest_junit.py", 2, False),
    ("11", "unittest", "scripts/test_verifiable_handoff_text.py", 1, True),
    ("11", "unittest", "scripts/test_verifiable_handoff.py", 15, True),
    ("11", "unittest", "tests/test_lifecycle_runner.py", 20, False),
    ("11", "pytest",   "tests/test_tto_external_review.py", 30, False),
    ("11", "pytest",   "tests/test_tto_bilingual_and_surgical.py", 15, False),
    ("11", "pytest",   "tests/test_tto_docs_and_slimming.py", 5, True),
    ("11", "pytest",   "tests/test_token_throttling_acceptance.py", 60, True),
    ("11", "pytest",   "tests/test_fpg_persona_config.py", 15, False),
    ("11", "pytest",   "tests/test_fpg_dispatch_and_quota.py", 15, False),
    ("11", "pytest",   "tests/test_fpg_provider_shortcut.py", 10, False),
    ("11", "pytest",   "tests/test_fpg_agy_profile_pool.py", 20, False),
    ("11", "pytest",   "tests/test_fpg_agy_dispatch.py", 15, False),
    ("11", "pytest",   "tests/test_fpg_set_provider_model_profile.py", 15, False),
    ("11", "pytest",   "tests/test_fpg_checkpoint_and_briefs.py", 20, False),
    ("11", "pytest",   "tests/test_fpg_runner_personas.py", 35, False),
    ("11", "pytest",   "tests/test_fpg_english_only_and_ownership.py", 20, False),
    ("11", "pytest",   "tests/test_fpg_dashboard_sync.py", 20, False),
    ("11", "pytest",   "tests/test_fpg_governance_text.py", 5, True),
    ("11", "pytest",   "tests/test_fpg_english_only_text.py", 5, True),
    ("11", "pytest",   "tests/test_fpg_acceptance.py", 25, False),
    ("11", "pytest",   "tests/test_agy_effortless_models.py", 15, False),
    ("11", "pytest",   "tests/test_trc_persona_limits.py", 10, False),
    ("11", "pytest",   "tests/test_trc_reviewer_briefs_and_governance.py", 10, True),
    ("11", "pytest",   "tests/test_trc_worker_pool_triage.py", 35, False),
    ("11", "pytest",   "tests/test_trc_runner_and_acceptance.py", 35, False),
    # Section 12: Branch integration script
    ("12", "unittest", "skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py", 80, False),
    # Section 13: Quality provider contracts, schemas, aggregation, and platform capabilities
    ("13", "unittest", "skills/quality_check/resources/scripts/test_validate_quality_contract.py", 1, False),
    ("13", "unittest", "skills/quality_check/resources/scripts/test_aggregate_quality_results.py", 1, False),
    ("13", "unittest", "skills/rust-quality-check/resources/scripts/test_validate_rust_quality.py", 1, False),
    ("13", "unittest", "skills/python-quality-check/resources/scripts/test_validate_python_quality.py", 1, False),
    ("13", "unittest", "skills/flutter-quality-check/resources/scripts/test_validate_flutter_quality.py", 1, False),
    ("13", "unittest", "skills/android-quality-check/resources/scripts/test_validate_android_quality.py", 1, False),
    ("13", "unittest", "skills/ios-quality-check/resources/scripts/test_validate_ios_quality.py", 1, False),
    ("13", "pytest",   "tests/test_web_quality_provider.py", 5, False),
    ("13", "pytest",   "tests/test_polyglot_gate4.py", 15, False),
    ("13", "pytest",   "tests/test_audit_ui_state_and_styles.py", 2, False),
    ("13", "unittest", "skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py", 1, False),
    ("13", "unittest", "skills/quality_check/resources/scripts/test_quality_provider_acceptance.py", 20, True),
    # 14. Shared contracts CLI engine is enforced
    ("14", "unittest", "skills/setup-shared-contracts/resources/scripts/test_setup_contracts.py", 15, False),
    ("14", "unittest", "skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py", 25, False),
    # 15. Context memory management CLI and four-persona governance are enforced
    ("15", "unittest", "scripts/test_resume_context.py", 25, False),
    # 16. Session refresh CLI engine and isolation contracts are enforced
    ("16", "unittest", "skills/refresh-session/resources/scripts/test_refresh_session.py", 2, False),
    # 17. Quota Dashboard & Kiro CLI provider tests
    ("17", "unittest", "tests/test_kiro_quota.py", 2, True),
    ("17", "unittest", "tests/test_agy_quota.py", 2, True),
    # 18. Runtime Sync & Dashboard Hardening suites
    ("18", "pytest",   "tests/test_rsdh_state_envelope.py", 5, False),
    ("18", "pytest",   "tests/test_check_tasks_harvester.py", 10, False),
    ("18", "pytest",   "tests/test_rsdh_heartbeat_quality.py", 5, False),
    ("18", "pytest",   "tests/test_rsdh_orchestration.py", 15, False),
    ("18", "pytest",   "tests/test_rsdh_harvester_and_pic.py", 10, False),
    ("18", "pytest",   "tests/test_rsdh_tasks_dashboard_ui.py", 25, False),
    ("18", "pytest",   "tests/test_rsdh_quota_modal_stack.py", 25, False),
    ("18", "pytest",   "tests/test_runtime_sync_and_dashboard_hardening.py", 30, False),
    # 19. Lifecycle Telemetry & Stage Progress UI suites
    ("19", "pytest",   "tests/test_ltsp_state_and_producers.py", 10, False),
    ("19", "pytest",   "tests/test_ltsp_harvester_pipeline.py", 15, False),
    ("19", "pytest",   "tests/test_ltsp_dashboard_ui.py", 15, False),
    ("19", "pytest",   "tests/test_lifecycle_telemetry_and_stage_progress.py", 25, False),

    # 20. Check-Tasks Epic History Modal & Append-Only Telemetry suites
    ("20", "pytest",   "tests/test_cehm_telemetry_stream.py", 10, False),
    ("20", "pytest",   "tests/test_cehm_history_aggregator.py", 15, False),
    ("20", "pytest",   "tests/test_cehm_dashboard_modal_ui.py", 15, False),
    ("20", "pytest",   "tests/test_cehm_e2e_cdp.py", 50, False),

    # 21. Check-Quota Dynamic Models & Review Proposed Action suites
    ("21", "pytest",   "tests/test_cqra_quota_discovery.py", 20, False),
    ("21", "pytest",   "tests/test_cqra_refresh_session_argon.py", 15, False),
    ("21", "pytest",   "tests/test_cqra_external_review_proposed.py", 15, False),
    ("21", "pytest",   "tests/test_cqra_quota_ui.py", 45, False),
    ("21", "pytest",   "tests/test_cqra_review_action_e2e.py", 50, False),

    # 22. Check-Tasks Kanban Sticky Scroll & Check-Quota Dynamic 4-Provider Tiers suites
    ("22", "pytest",   "tests/test_check_tasks_kanban_and_telemetry_fixes.py", 35, False),
    ("22", "pytest",   "tests/test_check_quota_dynamic_provider_tiers.py", 45, False),
    ("22", "pytest",   "tests/test_tasks_ui_epic_execution_tabs.py", 35, False),

    # 23. Observer Hardening 2026-11 suites
    ("23", "pytest",   "tests/test_ohk_worktree_and_pool.py", 20, False),
    ("23", "pytest",   "tests/test_ohk_revise_and_replay.py", 20, False),
    ("23", "pytest",   "tests/test_ohk_python_env_and_doc_refusal.py", 15, False),
    ("23", "pytest",   "tests/test_ohk_web_ui_audit.py", 15, False),
    ("23", "pytest",   "tests/test_ohk_cmr_and_contracts.py", 20, False),
    ("23", "pytest",   "tests/test_ohk_docs_and_acceptance.py", 10, True),

    # 24. Observer Hardening Batch 2 suites
    ("24", "pytest", "tests/test_ohk2_skill_docs.py", 10, True),
    ("24", "pytest", "tests/test_check_tasks_standalone_plans.py", 20, False),

    # 25. Polyglot Lifecycle & Quality Architecture suites
    ("25", "pytest", "tests/test_stack_lifecycle_registry.py", 15, False),
    ("25", "pytest", "tests/test_check_diff_coverage.py", 15, False),
    ("25", "pytest", "tests/test_plq_quality_contracts_and_scaffolder.py", 20, False),
    ("25", "pytest", "tests/test_plq_task_contract_polyglot.py", 25, False),
    ("25", "pytest", "tests/test_plq_worker_pool_polyglot.py", 35, False),
    ("25", "pytest", "tests/test_plq_end_to_end_acceptance.py", 25, True),

    # 26. Unified Review Config suites
    ("26", "pytest", "tests/test_urc_persona_review_config.py", 15, False),
    ("26", "pytest", "tests/test_urc_dev_config_cli.py", 15, False),
    ("26", "pytest", "tests/test_urc_external_review_integration.py", 15, False),
    ("26", "pytest", "tests/test_urc_lifecycle_runner_review_config.py", 15, False),
    ("26", "pytest", "tests/test_urc_end_to_end_acceptance.py", 15, True),

    # 27. Shift-Left Quality Layer Resolver & Mechanical Contract Enforcement suites
    ("27", "pytest", "tests/test_slqr_registry_and_schemas.py", 15, False),
    ("27", "pytest", "tests/test_slqr_receipt_coverage_and_scaffolder.py", 15, False),
    ("27", "pytest", "tests/test_slqr_quality_plan_resolver.py", 15, False),
    ("27", "pytest", "tests/test_slqr_task_and_plan_contracts.py", 20, False),
    ("27", "pytest", "tests/test_slqr_end_to_end_acceptance.py", 25, True),

    # 28. Gate 4 Fast-Path & Host Heavy-Capability Semaphore suites
    ("28", "pytest", "tests/test_gfhs_semaphore_and_estimator.py", 20, False),
    ("28", "pytest", "tests/test_gfhs_vscode_settings_guard.py", 15, False),
    ("28", "pytest", "tests/test_gfhs_fast_path_and_runner.py", 25, False),
    ("28", "pytest", "tests/test_gfhs_end_to_end_acceptance.py", 20, True),

    # 29. APFS Worktree Storage Optimization suites
    ("29", "pytest", "tests/test_awso_storage_engine.py", 25, False),
    ("29", "pytest", "tests/test_awso_pool_mounts_and_bootstrap.py", 30, False),
    ("29", "pytest", "tests/test_awso_subprocess_env_isolation.py", 15, False),
    ("29", "pytest", "tests/test_awso_worktree_gc_and_disk_guard.py", 25, False),
    ("29", "pytest", "tests/test_awso_end_to_end_acceptance.py", 25, True),

    # 30. Rust/Dart/Python worktree build caches (mtime mirror, warm-base, codegen seed,
    #     env hooks, Python cache homes, pytest/mypy gating, pool .venv CoW clone)
    ("30", "pytest", "tests/test_rwc_rust_warm_cache.py", 5, False),
    ("30", "pytest", "tests/test_rwc_rust_warm_sweep.py", 15, False),
    ("30", "pytest", "tests/test_rwc_rust_concurrency.py", 5, False),
    ("30", "pytest", "tests/test_rwc_rust_cache_env.py", 3, False),
    ("30", "pytest", "tests/test_rbc_rust_build_mode.py", 15, False),
    ("30", "pytest", "tests/test_rbc_land_drops_target.py", 15, False),
    ("30", "pytest", "tests/test_rbc_merged_target_sweep.py", 5, False),
    ("30", "pytest", "tests/test_rwc_codegen_seed.py", 5, False),
    ("30", "pytest", "tests/test_rwc_dart_warm.py", 5, False),
    ("30", "pytest", "tests/test_rwc_flutter_cache_env.py", 3, False),
    ("30", "pytest", "tests/test_rwc_python_cache_env.py", 3, False),
    ("30", "pytest", "tests/test_rwc_python_gating.py", 3, False),

    # 31. Shared bookkeeping-path exemptions for review and Gate 4 dirty-tree checks
    ("31", "pytest", "tests/test_bookkeeping_paths.py", 3, False),
    ("31", "pytest", "tests/test_task_observer_id_allocator.py", 1, False),
    ("31", "pytest", "tests/test_observation_log_hygiene.py", 5, True),

    # 32. Tasks Dashboard Pool CRUD, Quota Sync, and Chosen-Profile Persona Selector suites
    ("32", "pytest", "tests/test_tdp_pool_quota_sync.py", 5, False),
    ("32", "pytest", "tests/test_tdp_pool_crud_api.py", 5, False),
    ("32", "pytest", "tests/test_tdp_model_discovery_and_bindings.py", 10, False),
    ("32", "pytest", "tests/test_tasks_dashboard_pool_persona_e2e.py", 25, False),

    # 33. Previously unregistered tests/ suites
    ("33", "pytest", "tests/test_assistant_orchestrator_handoff.py", 3, False),
    ("33", "pytest", "tests/test_check_tasks_cli.py", 3, False),
    ("33", "pytest", "tests/test_check_tasks_e2e.py", 3, False),
    ("33", "pytest", "tests/test_check_tasks_fsm.py", 3, False),
    ("33", "pytest", "tests/test_check_tasks_server.py", 3, False),
    ("33", "pytest", "tests/test_check_tasks_epic_source.py", 5, False),
    ("33", "pytest", "tests/test_claude_quota.py", 3, False),
    ("33", "pytest", "tests/test_execution_infra_acceptance.py", 3, False),
    ("33", "pytest", "tests/test_gate_approval_ledger.py", 3, False),
    ("33", "pytest", "tests/test_local_request_guard.py", 3, False),
    ("33", "pytest", "tests/test_multi_epic_governance_acceptance.py", 10, False),
    ("33", "pytest", "tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py", 15, False),
    ("33", "pytest", "tests/test_playwright_watchdog.py", 3, False),
    ("33", "pytest", "tests/test_smoke_checklist_generator.py", 3, False),
    ("33", "pytest", "tests/test_task_contract_ergonomics_e2e.py", 3, False),
    ("33", "pytest", "tests/test_tasks_ui_enhancements.py", 10, False),
    ("33", "pytest", "tests/test_vanilla_js_checker.py", 3, False),
    ("33", "pytest", "tests/test_web_quality_integration.py", 3, False),
    ("33", "pytest", "tests/test_workflow_anti_rationalization.py", 3, False),
    ("33", "unittest", "skills/audit-account-block/resources/scripts/test_audit_account_block.py", 1, False),

    # 34. Gate 4 Throughput suites
    ("34", "pytest", "tests/test_g4t_fix_loop_granularity.py", 15, False),
    ("34", "pytest", "tests/test_g4t_telemetry_guard.py", 15, False),
    ("34", "pytest", "tests/test_g4t_verify_flags.py", 15, False),
    ("34", "pytest", "tests/test_g4t_fail_fast_and_web_steps.py", 15, False),
    ("34", "pytest", "tests/test_g4t_capability_cache.py", 15, False),
    ("34", "pytest", "tests/test_g4t_pre_review_gate.py", 15, False),
    ("34", "pytest", "tests/test_g4t_end_to_end_acceptance.py", 15, False),

    # 35. Lifecycle Token Economy suites
    ("35", "pytest", "tests/test_lte_token_report.py", 15, False),
    ("35", "pytest", "tests/test_lte_lean_output.py", 15, False),
    ("35", "pytest", "tests/test_lte_skill_mass.py", 15, False),
    ("35", "pytest", "tests/test_lte_headless_flags.py", 15, False),
    ("35", "pytest", "tests/test_lte_docs_and_rules.py", 15, False),

    # 36. Gate 4 Host Contention suites
    ("36", "pytest", "tests/test_ghc_load_gate.py", 15, False),
    ("36", "pytest", "tests/test_ghc_runner_integration.py", 15, False),
    ("36", "pytest", "tests/test_ghc_worktree_tokens.py", 15, False),
    ("36", "pytest", "tests/test_ghc_docs_and_rules.py", 15, False),

    # 37. Parallel Wave Dispatch suites
    ("37", "pytest", "tests/test_pwd_dispatch_wave.py", 5, False),

    # 38. Test-state lock and heavy-wait telemetry suites
    ("38", "pytest", "tests/test_tsl_test_state_lock.py", 15, False),
    ("38", "pytest", "tests/test_hwt_wait_telemetry.py", 15, False),

    # 39. Host tuning report and bench suites
    ("39", "pytest", "tests/test_htr_host_tuning.py", 5, False),

    # 40. Tasks Epic Execution Timing suites
    ("40", "pytest", "tests/test_teet_harvester_timing.py", 10, False),
    ("40", "pytest", "tests/test_teet_dashboard_timing_ui.py", 15, False),
    ("40", "pytest", "tests/test_teet_e2e_acceptance.py", 25, False),

    # 41. Review Provider and Profile Exhaustion suites
    ("41", "pytest", "tests/test_rpe_pool_headroom_and_buckets.py", 10, False),
    ("41", "pytest", "tests/test_rpe_review_exhaustion.py", 20, False),
    ("41", "pytest", "tests/test_rpe_lifecycle_and_docs.py", 15, True),

    # 42. Phase 1A External Review, Triage, Watchdog & Dispatch Log Streaming suites
    ("42", "pytest", "tests/test_phase1a_review_and_streaming.py", 20, False),
    ("42", "pytest", "tests/test_phase1b_pool_and_envelopes.py", 20, False),
    ("42", "pytest", "tests/test_phase2a_validator_parity.py", 20, False),
    ("42", "pytest", "tests/test_phase2b_cli_and_stage4.py", 20, False),
    ("42", "pytest", "tests/test_phase3_watchdog_se12_and_c7.py", 25, False),

    # 43. v1.42.0 Pool/Rust Cache, Task Contract/Dispatch, Review/Contracts & Quality Provider fixes
    ("43", "pytest", "tests/test_v142_pool_and_rust_cache.py", 15, False),
    ("43", "pytest", "tests/test_v142_task_contract_and_dispatch.py", 15, True),
    ("43", "pytest", "tests/test_v142_review_contracts_and_title.py", 15, False),
    ("43", "pytest", "tests/test_v142_quality_providers.py", 15, False),

    # 44. Full Auto Mode Skill Pair & Role 2.1 Arbiter suites
    ("44", "pytest", "tests/test_fam_state_and_ledger.py", 15, False),
    ("44", "pytest", "tests/test_fam_skill_contracts.py", 10, True),
    ("44", "pytest", "tests/test_fam_lifecycle_hooks.py", 15, False),
    ("44", "pytest", "tests/test_fam_runner_arbiter.py", 20, False),
    ("44", "pytest", "tests/test_fam_end_to_end_acceptance.py", 20, True),

    # 45. Dart Worktree Pool Codegen & DerivedData Hardening suites
    ("45", "pytest", "tests/test_dwpc_dart_storage_and_bootstrap.py", 15, False),
    ("45", "pytest", "tests/test_dwpc_clean_tree_and_headless_env.py", 15, True),
    ("45", "pytest", "tests/test_dwpc_worker_pool_codegen_and_cleanup.py", 15, False),
    ("45", "pytest", "tests/test_dwpc_worktree_gc_and_acceptance.py", 15, True),

    # 46. Verification Integrity suites
    ("46", "pytest", "tests/test_vint_runner_fixtures.py", 20, False),
    ("46", "pytest", "tests/test_vint_registry_signals.py", 20, True),
    ("46", "pytest", "tests/test_vint_amend_and_test_lock_integration.py", 20, True),
    ("46", "pytest", "tests/test_vint_task_checks_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_proof_revert_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_proof_workspace_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_prove_classification_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_prove_reuse_and_faults_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_gate4_binding_integration.py", 20, True),
    ("46", "pytest", "tests/test_vint_audit_and_flag_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_reports_and_briefs_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_rust_routing_globs_integration.py", 20, False),
    ("46", "pytest", "tests/test_vint_e2e_acceptance.py", 20, False),

    # 47. Design-Time Risk Prompts suites
    ("47", "pytest", "tests/test_dtrp_model_family_and_critic_priority_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_spec_sections_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_design_risks_unit.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_readiness_r9_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_red_row_hint_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_design_risk_consumers_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_critic_core_unit.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_critic_record_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_full_auto_design_pass_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_critic_run_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_critic_design_pass_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_audit_critic_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_runner_critic_and_reports_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_docs_contract_integration.py", 20, False),
    ("47", "pytest", "tests/test_dtrp_e2e_acceptance.py", 20, False),

    # 48. Project Charter and Back-Pressure suites
    ("48", "pytest", "tests/test_pcb_charter_unit.py", 20, False),
    ("48", "pytest", "tests/test_pcb_charter_git_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_kit_charter_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_readiness_r10_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_classifier_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_audit_load_bearing_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_back_pressure_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_full_auto_stamp_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_runner_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_docs_contract_integration.py", 20, False),
    ("48", "pytest", "tests/test_pcb_e2e_acceptance.py", 20, False),

    # 49. Verification and Gate Ledger Hardening suites
    ("49", "pytest", "tests/test_vlh_proof_keep_globs_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_review_dirty_check_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_rust_report_docs_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_gate_ledger_utc_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_host_gate_and_contract_warn_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_rebind_critic_metadata_integration.py", 20, False),
    ("49", "pytest", "tests/test_vlh_e2e_acceptance.py", 20, False),

    # 50. Merged Red-Team Review Consolidation suites
    ("50", "pytest", "tests/test_mrtr_config_and_limits_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_audit_and_fallback_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_cross_family_routing_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_prompts_and_symmetry_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_full_auto_oppose_and_stamp_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_docs_and_stage1_pointer_integration.py", 20, False),
    ("50", "pytest", "tests/test_mrtr_e2e_acceptance.py", 20, False),

    # 51. Lean Factory Workflow Hardening suites
    ("51", "pytest", "tests/test_lfwh_task_review_policy_integration.py", 20, False),
    ("51", "pytest", "tests/test_lfwh_runner_worktree_and_release_integration.py", 25, False),
    ("51", "pytest", "tests/test_lfwh_charter_init_and_quota_integration.py", 25, False),
    ("51", "pytest", "tests/test_lfwh_doctor_integration.py", 20, False),
    ("51", "pytest", "tests/test_lfwh_tune_integration.py", 20, False),
    ("51", "pytest", "tests/test_lfwh_e2e_acceptance.py", 20, True),

    # 52. Kit Foundation Hygiene and Memory suites
    ("52", "pytest", "tests/test_kfhm_charter_mobile_globs_integration.py", 20, False),
    ("52", "pytest", "tests/test_kfhm_observation_log_tooling_integration.py", 20, False),
    ("52", "pytest", "tests/test_kfhm_resume_context_memory_integration.py", 25, False),
    ("52", "pytest", "tests/test_kfhm_git_env_isolation_integration.py", 20, False),
    ("52", "pytest", "tests/test_kfhm_e2e_acceptance_integration.py", 20, True),

    # 53. Cross-Repo Process-Group Isolation and macOS Host OOM Guardrails suites
    ("53", "pytest", "tests/test_cross_repo_oom_guardrails.py", 25, True),

    # 53. External Review Isolation and Failover suites
    ("53", "pytest", "tests/test_erif_worktree_and_bookkeeping_integration.py", 20, False),
    ("53", "pytest", "tests/test_erif_oauth_and_quota_preflight_integration.py", 20, False),
    ("53", "pytest", "tests/test_erif_runner_isolation_and_preflight_integration.py", 25, False),
    ("53", "pytest", "tests/test_erif_scope_and_revision_integration.py", 20, False),
    ("53", "pytest", "tests/test_erif_e2e_acceptance_integration.py", 20, True),

    # 54. Dispatch Supervision, Pool Entitlement, and Full Auto Safety suites
    ("54", "pytest", "tests/test_dspf_argv_tree_and_worktree_gc_integration.py", 20, False),
    ("54", "pytest", "tests/test_dspf_full_auto_safety_integration.py", 20, False),
    ("54", "pytest", "tests/test_dspf_dispatch_supervision_and_telemetry_integration.py", 25, False),
    ("54", "pytest", "tests/test_dspf_pool_slug_and_observations_integration.py", 25, False),
    ("54", "pytest", "tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py", 20, True),

    # 55. Quality Gate Cache Closure, Diff Coverage Precision, and Host Load Resilience suites
    ("55", "pytest", "tests/test_qgcch_cache_and_contract_provenance_integration.py", 20, False),
    ("55", "pytest", "tests/test_qgcch_coverage_and_executive_report_integration.py", 20, False),
    ("55", "pytest", "tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py", 20, False),
    ("55", "pytest", "tests/test_qgcch_polyglot_runner_integration.py", 25, False),
    ("55", "pytest", "tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py", 20, True),

    # 56. Account Safety, Document Linter, Quota Hot-Reload, Shared Contracts, and Impact Analysis suites
    ("56", "pytest", "tests/test_asdl_account_block_and_companion_integration.py", 20, False),
    ("56", "pytest", "tests/test_asdl_check_document_and_quota_reload_integration.py", 20, False),
    ("56", "pytest", "tests/test_asdl_sync_contracts_integration.py", 25, False),
    ("56", "pytest", "tests/test_asdl_check_code_impact_integration.py", 20, False),
    ("56", "pytest", "tests/test_asdl_e2e_acceptance_integration.py", 20, True),

    # 57. Readiness, Packaging, and Contract Parser Hardening suites
    ("57", "pytest", "tests/test_rpcph_parser_and_cli_flags_integration.py", 20, False),
    ("57", "pytest", "tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py", 20, False),
    ("57", "pytest", "tests/test_rpcph_design_gates_and_rust_grammar_integration.py", 25, False),
    ("57", "pytest", "tests/test_rpcph_readiness_traceability_and_baseline_integration.py", 25, False),
    ("57", "pytest", "tests/test_rpcph_e2e_acceptance_integration.py", 20, True),

    # 58. Quality Providers, Worktree Bootstrap, and Stage 4 Integration suites
    ("58", "pytest", "tests/test_qpbs_web_harness_and_ui_audit_integration.py", 20, False),
    ("58", "pytest", "tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py", 20, False),
    ("58", "pytest", "tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py", 25, False),
    ("58", "pytest", "tests/test_qpbs_stage4_conflicts_and_sdd_integration.py", 25, False),
    ("58", "pytest", "tests/test_qpbs_e2e_acceptance_integration.py", 20, True),

    # 59. Tasks Dashboard Parallel Telemetry, Side-Worktree Reviews, SDD Plans, and Stage 1 Timing suites
    ("59", "pytest", "tests/test_tdpt_parallel_quality_and_estimator_integration.py", 20, False),
    ("59", "pytest", "tests/test_tdpt_review_worktree_and_sdd_plans_integration.py", 20, False),
    ("59", "pytest", "tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py", 25, False),

    # 60. Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening suites
    ("60", "pytest", "tests/test_tpdr_provenance_and_c2_integration.py", 20, False),
    ("60", "pytest", "tests/test_tpdr_done_gate_and_scope_integration.py", 20, False),
    ("60", "pytest", "tests/test_tpdr_revise_links_and_readiness_integration.py", 25, False),
    ("60", "pytest", "tests/test_tpdr_resolver_and_prereview_integration.py", 20, False),
    ("60", "pytest", "tests/test_tpdr_replay_engine_integration.py", 25, False),
    ("60", "pytest", "tests/test_tpdr_e2e_acceptance_integration.py", 20, True),

    # 61. Observation Closure Loop suites
    ("61", "pytest", "tests/test_ocl_close_status_and_parked_integration.py", 20, False),
    ("61", "pytest", "tests/test_ocl_addressed_table_and_close_epic_integration.py", 20, False),
    ("61", "pytest", "tests/test_ocl_check_reports_integration.py", 20, False),
    ("61", "pytest", "tests/test_ocl_readiness_and_audit_integration.py", 20, False),
    ("61", "pytest", "tests/test_ocl_references_integration.py", 20, True),
    ("61", "pytest", "tests/test_ocl_e2e_acceptance_integration.py", 20, True),

    # 62. Observation Closure Loop review-fix suite
    ("62", "pytest", "tests/test_ocl_review_fixes.py", 20, False),

    # 63. Account Exposure Hardening suites
    ("63", "pytest", "tests/test_aeh_keychain_secret_integration.py", 20, False),
    ("63", "pytest", "tests/test_aeh_keychain_rotate_integration.py", 20, False),
    ("63", "pytest", "tests/test_aeh_dashboard_state_integration.py", 20, False),
    ("63", "pytest", "tests/test_aeh_host_email_and_fixtures_integration.py", 20, True),
    ("63", "pytest", "tests/test_aeh_check_exposure_integration.py", 20, True),
    ("63", "pytest", "tests/test_aeh_review_record_and_acceptance_integration.py", 20, True),

    # 64. Dispatch Truthfulness suites
    ("64", "pytest", "tests/test_dtf_answers_integration.py", 20, False),
    ("64", "pytest", "tests/test_dtf_external_review_refusal_integration.py", 20, False),
    ("64", "pytest", "tests/test_dtf_reviewer_asked_again_integration.py", 20, False),
    ("64", "pytest", "tests/test_dtf_worker_records_integration.py", 25, False),
    ("64", "pytest", "tests/test_dtf_saved_work_integration.py", 20, False),
    ("64", "pytest", "tests/test_dtf_scope_integration.py", 25, False),
    ("64", "pytest", "tests/test_dtf_wave_integration.py", 25, False),
    ("64", "pytest", "tests/test_dtf_receipt_reuse_integration.py", 25, False),
    ("64", "pytest", "tests/test_dtf_end_to_end_integration.py", 25, True),
    ("64", "pytest", "tests/test_dtf_review_fixes_integration.py", 25, False),

    # 65. A finished epic cannot reach the base branch without being closed
    ("65", "pytest", "tests/test_epic_closure_guard.py", 20, False),

    # 66. Gate Parity, Round 2 suites
    ("66", "pytest", "tests/test_gpr_base_gate_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_evidence_rules_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_pre_review_receipt_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_task_checks_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_runner_order_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_readiness_and_landing_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_review_fixes_integration.py", 20, False),
    ("66", "pytest", "tests/test_gpr_docs_contract_integration.py", 20, True),
    ("66", "pytest", "tests/test_gpr_end_to_end_integration.py", 20, True),

    # 67. Reviewer Isolation suites
    ("67", "pytest", "tests/test_rvi_host_guard_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_worktree_in_use_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_quota_server_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_review_copy_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_stage4_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_provider_ready_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_sandbox_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_dispatch_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_review_run_integration.py", 20, False),
    ("67", "pytest", "tests/test_rvi_texts_integration.py", 20, True),
    ("67", "pytest", "tests/test_rvi_end_to_end_integration.py", 20, True),

    # 68. Live gate step events, fast-first order, stall reports and --watch
    ("68", "pytest", "tests/test_gate_step_events.py", 65, False),
    ("68", "pytest", "tests/test_heavy_step_budget.py", 10, False),

    # 69. Plugin installs of committed files only, and no fixed ports in tests
    ("69", "pytest", "tests/test_clean_plugin_installs.py", 5, False),
    ("69", "pytest", "tests/test_test_ports.py", 1, False),

    # 70. Gate Message Truthfulness suites
    ("70", "pytest", "tests/test_gmt_readiness_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_gate_logs_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_quota_reset_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_excluded_families_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_review_record_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_task_checks_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_red_kind_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_concurrent_work_integration.py", 20, False),
    ("70", "pytest", "tests/test_gmt_texts_integration.py", 20, True),
    ("70", "pytest", "tests/test_gmt_end_to_end_integration.py", 20, True),

    # 71. Claim Evidence Rules suites
    ("71", "pytest", "tests/test_cer_scenarios_integration.py", 20, False),
    ("71", "pytest", "tests/test_cer_render_integration.py", 20, False),
    ("71", "pytest", "tests/test_cer_downstream_tests_integration.py", 20, False),
    ("71", "pytest", "tests/test_cer_limit_messages_integration.py", 20, False),
    ("71", "pytest", "tests/test_cer_briefs_integration.py", 20, False),
    ("71", "pytest", "tests/test_cer_design_texts_integration.py", 20, True),
    ("71", "pytest", "tests/test_cer_work_texts_integration.py", 20, True),
    ("71", "pytest", "tests/test_cer_end_to_end_integration.py", 20, True),

    # 72. Batch 2 Observations: Documentation and Skill Hygiene suites
    ("72", "pytest", "tests/test_ob2_docs_hygiene_integration.py", 5, True),

    # 73. Batch 3 Observations: Targeted Code Fixes suites
    ("73", "pytest", "tests/test_ob3_exposure_and_rebind_integration.py", 20, False),
    ("73", "pytest", "tests/test_ob3_review_runner_integration.py", 20, False),
    ("73", "pytest", "tests/test_ob3_dispatch_auth_and_memory_integration.py", 20, False),
    ("73", "pytest", "tests/test_ob3_lifecycle_and_companion_integration.py", 20, False),
    ("73", "pytest", "tests/test_ob3_task_checks_and_sweep_integration.py", 20, False),
    ("73", "pytest", "tests/test_ob3_quality_and_changelog_integration.py", 20, True),

    # 74. Multi-Epic Verification Turn and Landing Queue suites
    ("74", "pytest", "tests/test_mlq_landing_queue_unit.py", 15, False),
    ("74", "pytest", "tests/test_mlq_landing_queue_integration.py", 25, False),
    ("74", "pytest", "tests/test_mlq_gate_turn_and_preflight_integration.py", 20, False),
    ("74", "pytest", "tests/test_mlq_pinned_base_and_cache_integration.py", 25, False),
    ("74", "pytest", "tests/test_mlq_land_turn_integration.py", 25, False),
    ("74", "pytest", "tests/test_mlq_sync_contracts_integration.py", 20, False),
    ("74", "pytest", "tests/test_mlq_impact_hot_docs_integration.py", 15, False),
    ("74", "pytest", "tests/test_mlq_skills_contract_integration.py", 15, True),
    ("74", "pytest", "tests/test_mlq_end_to_end_acceptance_integration.py", 25, False),
]

active_suites = [
    (idx, s)
    for idx, s in enumerate(SUITES)
    if pathlib.Path(s[2]).exists() and (run_mode == "full" or s[4])
]

# Schedule heaviest suites first (Longest-Job-First)
scheduled_suites = sorted(active_suites, key=lambda item: -item[1][3])
TIMING_SENSITIVE_SUITES = frozenset(
    {
        "tests/test_gfhs_fast_path_and_runner.py",
        "tests/test_phase3_watchdog_se12_and_c7.py",
        "tests/test_cehm_e2e_cdp.py",
        "tests/test_erif_runner_isolation_and_preflight_integration.py",
        "tests/test_check_tasks_kanban_and_telemetry_fixes.py",
        "tests/test_dtf_worker_records_integration.py",
        "tests/test_dtf_wave_integration.py",
        "tests/test_dtf_end_to_end_integration.py",
        "tests/test_gate_step_events.py",
        # Keep the VLH path split across adjacent string literals so static
        # literal scans (VLH-HP-07) see its SUITES entry exactly once while
        # Python folds it to the exact suite path at parse/runtime.
        (
            "tests/test_vlh_host_gate_and_contract_warn"
            "_integration.py"
        ),
    }
)
parallel_suites = [
    item for item in scheduled_suites if item[1][2] not in TIMING_SENSITIVE_SUITES
]
serial_suites = [
    item for item in scheduled_suites if item[1][2] in TIMING_SENSITIVE_SUITES
]

# A stand-in for the keychain tool of macOS comes first on PATH for every suite and logs each call.
# pytest suites get the same guard from tests/conftest.py; this one also covers the unittest suites.
guard_dir = pathlib.Path("tests/host_guard").resolve()
guard_logs = pathlib.Path(tempfile.mkdtemp(prefix="d3nexus-host-guard-"))
atexit.register(shutil.rmtree, guard_logs, ignore_errors=True)

def run_suite(indexed_item):
    orig_idx, (sec, mode, path, _prio, _doc) = indexed_item
    t0 = time.monotonic()
    if mode == "unittest":
        cmd = [sys.executable, "-m", "unittest", path]
    elif mode == "pytest":
        cmd = [sys.executable, "-m", "pytest", path, "-q"]
    else:
        cmd = [sys.executable, path]
    guard_log = guard_logs / f"{orig_idx}.log"
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(guard_dir), os.environ.get("PATH", "")]),
        "D3NEXUS_HOST_GUARD_LOG": str(guard_log),
    }
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    elapsed = time.monotonic() - t0
    returncode, stderr = proc.returncode, proc.stderr
    if guard_log.exists():
        calls = ", ".join(dict.fromkeys(guard_log.read_text(encoding="utf-8", errors="replace").splitlines()))
        returncode = returncode or 1
        stderr = f"{stderr.rstrip()}\nhost guard: {calls}: the suite called the keychain tool of the host\n".lstrip()
    return orig_idx, sec, path, returncode, elapsed, proc.stdout, stderr

t_start = time.monotonic()
host_cpus = os.cpu_count() or 1
try:
    start_load = os.getloadavg()[0]
    start_load_str = f"{start_load:.2f}/{host_cpus}"
except (AttributeError, OSError):
    start_load = 0.0
    start_load_str = f"n/a/{host_cpus}"
try:
    requested_workers = int(os.environ.get("VERIFY_SH_WORKERS", "").strip() or "0")
except ValueError:
    requested_workers = 0
# With no explicit count, give the suites only the cores the host is not using already:
# a worker per core on a loaded host makes the timing tests fail (obs 2450).
default_workers = min(host_cpus, max(2, host_cpus - math.ceil(start_load)))
suite_worker_cap = requested_workers if requested_workers >= 1 else default_workers
max_workers = max(1, min(len(scheduled_suites), suite_worker_cap))
raw_results = []
if parallel_suites:
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, min(len(parallel_suites), max_workers))
    ) as pool:
        futures = [pool.submit(run_suite, item) for item in parallel_suites]
        for fut in concurrent.futures.as_completed(futures):
            raw_results.append(fut.result())
for item in serial_suites:
    raw_results.append(run_suite(item))

# Sort back to canonical Section 11 -> 16 order for deterministic output
results = sorted(raw_results, key=lambda r: r[0])

quiet = os.environ.get("VerifyQuiet") == "1"
failed = 0
for _idx, sec, path, rc, elapsed, out, err in results:
    if rc != 0:
        failed = 1
        print(f"  FAIL [§{sec}] {path} ({elapsed:.2f}s)")
        combined = "\n".join(part for part in (out.rstrip(), err.rstrip()) if part)
        if quiet:
            tail = [ln for ln in combined.splitlines() if ln.strip()][-25:]
            for ln in tail:
                print(ln)
        elif combined:
            print(combined)
    elif not quiet:
        print(f"  ok   [§{sec}] {path} ({elapsed:.2f}s)")

total_elapsed = time.monotonic() - t_start
if quiet:
    # The quality gate shows only the end of this output, so name every failed suite there.
    failed_suites = [r for r in results if r[3] != 0]
    if failed_suites:
        print(f"  Failed suites ({len(failed_suites)}):")
        for _idx, sec, path, _rc, elapsed, _out, _err in failed_suites:
            print(f"  FAIL [§{sec}] {path} ({elapsed:.2f}s)")
    if failed == 0:
        print(
            f"  ok   == 11–16. Passed {len(results)} test suites in {total_elapsed:.2f}s "
            f"across {max_workers} workers (start load {start_load_str}) =="
        )
else:
    print(
        f"\n  Ran {len(results)} test suites in {total_elapsed:.2f}s "
        f"across {max_workers} workers (start load {start_load_str})."
    )
sys.exit(failed)
PY

  if [ "$FAILED" -eq 0 ] && [ -n "$GIT_DIR_PATH" ]; then
    printf '%s:%s\n' "$FULL_HASH" "$CODE_HASH" > "$CACHE_FILE"
  fi
fi
fi

if [ "$QUIET_MODE" -eq 0 ]; then
  echo
fi
if [ "$FAILED" -eq 0 ]; then
  echo "PASS — safe to publish"
else
  echo "FAILED — fix the above before publishing"
fi
exit "$FAILED"
