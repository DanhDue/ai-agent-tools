# Quality Gate Cache Closure, Diff Coverage Precision, and Host Load Resilience BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [QGCCH-HP-01] [Tier C - Integration] Linked-worktree capability cache lookup misses with required_output_missing when unstored build outputs are absent and hits once materialized without escaping tmp_path
Given a temporary primary git repository in "tmp_path" with a linked second worktree "wt_b" sharing "<git-common-dir>/d3nexus/quality-cache/", a cache entry declaring "closure: ['src/lib.rs']", "artifacts: ['build/report.json']", and "required_outputs: ['target/bindings.wasm', 'pkg']", and a pre-run snapshot of the checkout ".devtool/state/" directory (excluding transient "quality_active.json" and "*.lock")
When worktree A materializes "build/report.json", "target/bindings.wasm", and "pkg/index.js" and calls "_capability_cache.store()", and fresh linked worktree "wt_b" (where "target/bindings.wasm" and "pkg/" do not exist) calls "_capability_cache.lookup()" first before building and a second time after creating "target/bindings.wasm" and "pkg/index.js"
Then the first "lookup()" in "wt_b" returns "hit" equal to False and "reason" equal to "required_output_missing" without writing "build/report.json" into "wt_b"
And the second "lookup()" in "wt_b" returns "hit" equal to True, restores "wt_b/build/report.json" byte-for-byte, and leaves the live checkout ".devtool/state/" snapshot byte-identical

Scenario: [QGCCH-HP-02] [Tier C - Integration] Read-only _capability_cache.peek reports would_hit, required_output_missing, and key_commands_unprobed without copying artifacts or spawning key_commands
Given a warmed capability cache generation in "<git-common-dir>/d3nexus/quality-cache/" storing "artifacts: ['build/out.txt']" and requiring "required_outputs: ['dist/app.wasm']" across linked worktrees "wt_ready" (containing "dist/app.wasm" but not "build/out.txt") and "wt_cold" (missing both files), plus a second cache entry declaring "key_commands: [['python3', '-c', 'open(\"ran_key_cmd\", \"w\").write(\"1\")']]" with an existing cache record on "wt_ready"
When "_capability_cache.peek()" executes against "wt_ready" and "wt_cold" for the first entry and against "wt_ready" for the "key_commands" entry
Then "peek()" on "wt_ready" returns "would_hit" equal to True and "reason" equal to "hit", "peek()" on "wt_cold" returns "would_hit" equal to False and "reason" equal to "required_output_missing", and "wt_ready/build/out.txt" and "wt_cold/build/out.txt" remain absent on disk
And "peek()" on the "key_commands" entry returns "would_hit" equal to None and "reason" equal to "key_commands_unprobed" while "wt_ready/ran_key_cmd" is never created on disk

Scenario: [QGCCH-HP-03] [Tier C - Integration] check_diff_coverage returns NOT_APPLICABLE with unmeasured_source_files when 0 executable lines match --source-ext instead of PASS 100.0%
Given a temporary git repository on branch "feature" diverged from "main" whose diff modifies "scripts/helper.py" and "docs/guide.md" with zero modified ".dart" lines alongside a Dart LCOV report "coverage/lcov.info" covering "lib/main.dart" (10/10 lines)
When "check_diff_coverage.py coverage/lcov.info --diff-base main --source-ext .dart --min-diff-coverage 90" runs in "--json" and text modes without "--min-coverage", and runs in "--json" and text modes with "--min-coverage 80"
Then the diff-only invocations exit with code 0, JSON "status" equals "NOT_APPLICABLE", "diff_coverage_pct" is null, "not_applicable_reason.code" equals "scope_unmodified", "unmeasured_source_files" contains "scripts/helper.py", and text output starts with "NOT_APPLICABLE: diff=n/a" (never "diff=100.0%")
And the combined "--min-coverage 80" invocations exit with code 0, JSON "status" equals "PASS", "coverage_pct" equals 100.0, "diff_coverage_pct" is null, and text output contains "diff=n/a"

Scenario: [QGCCH-HP-04] [Tier C - Integration] Memory-pressure HostBusyError attaches sorted top-5 RSS process diagnostics while load_ratio preserves lightweight busy reasons
Given mocked host memory pressure at level 2 against a gate threshold of 2 and a deterministic "ps -axo pid=,rss=,comm=" table containing 7 processes whose top RSS entries are "node" (pid 410, 2048000 KiB) and "rust-analyzer" (pid 512, 1024000 KiB)
When "_host_heavy_semaphore.wait_for_host_capacity()" exhausts a 0s wait budget on memory pressure, and separately exhausts a 0s wait budget on "load_ratio" (load 16.0 on 8 CPUs, memory gate 0)
Then the memory-pressure run raises "HostBusyError" with "kind" equal to "memory_pressure", "top_rss[0]" equal to "node(pid=410, 2000MB)", and "reason" containing "[top RSS: node(pid=410, 2000MB), rust-analyzer(pid=512, 1000MB)"
And the load-ratio run raises "HostBusyError" with "kind" equal to "load_ratio" and "top_rss" equal to "()"

Scenario: [QGCCH-HP-05] [Tier C - Integration] verify_polyglot_registry resolve_default_base_ref honors 5-step priority with ancestor-aware origin/HEAD and receipt base_ref rebinding
Given temporary git repositories exercising (1) explicit "--base-ref custom-trunk", (2) "check_quality.json" declaring "base_ref: 'develop'", (3) ".agents/contract_map.json" declaring "base_ref: 'release/v1'" (plus a malformed JSON "contract_map.json" falling through cleanly to step 4), (4) "refs/remotes/origin/HEAD -> refs/remotes/origin/develop" where local "develop" is 1 commit behind "origin/develop" (strict ancestor) vs 1 commit ahead of "origin/develop", and (5) a local-only "git init -b develop" repository with no "origin" remote
When "verify_polyglot_registry.py" resolves "base_ref" without "--base-ref" in cases (2) through (5), with "--base-ref" in case (1), and runs "--rebind-if-code-unchanged" on a metadata commit whose "gate4_receipt.json" recorded "base_ref: 'develop'"
Then cases (1), (2), (3), and (5) resolve "custom-trunk", "develop", "release/v1", and "develop" respectively, malformed "contract_map.json" falls through without "JSONDecodeError", step (4) selects "origin/develop" when local "develop" is behind and "develop" when local "develop" is ahead, and "--rebind-if-code-unchanged" rebinds cleanly using "develop"

Scenario: [QGCCH-HP-06] [Tier C - Integration] verify_polyglot_registry --plan previews dry-run cache status without side effects and --no-cache forces live execution while refreshing cache records
Given a temporary git repository with a cached generic provider capability "core:lint" and a web provider capability "web:lint" where "core:lint" already has a valid cache hit at HEAD
When "verify_polyglot_registry.py --plan --compact" runs first, followed by "verify_polyglot_registry.py --execute --no-cache --compact" and a subsequent normal "verify_polyglot_registry.py --execute --compact"
Then "--plan" exits with code 0, outputs "PLAN:" lines showing "core:lint" as "would_hit" without spawning capability commands, creating "gate4_receipt.json", or writing ".devtool/state/quality_active.json"
And "--no-cache" executes both "core:lint" and "web:lint" live (invocation counters increment by 1) and refreshes the cache store so the subsequent normal run hits the cache and prints "GATE_PASS: core:lint (cache_hit: "

Scenario: [QGCCH-HP-07] [Tier C - Integration] scripts/verify.sh schedules CDP and host-gate suites in TIMING_SENSITIVE_SUITES, scrubs outer D3NEXUS_HOST_* overrides, and logs start load
Given the repository "scripts/verify.sh" and "tests/test_cehm_e2e_cdp.py" plus a synthetic single-suite "verify.sh" run invoked with outer "D3NEXUS_HOST_MEMORY_GATE=4" and "D3NEXUS_HOST_LOAD_MAX=0.01"
When "TIMING_SENSITIVE_SUITES" in "scripts/verify.sh" and "waitFor" in "tests/test_cehm_e2e_cdp.py" are inspected and the synthetic suite dumps its inherited environment and suite summary line
Then "TIMING_SENSITIVE_SUITES" contains both "tests/test_cehm_e2e_cdp.py" and "tests/test_vlh_host_gate_and_contract_warn_integration.py", and "waitFor" in "tests/test_cehm_e2e_cdp.py" defaults "timeoutMs" to 30000
And the synthetic suite observes "D3NEXUS_HOST_MEMORY_GATE" and "D3NEXUS_HOST_LOAD_MAX" unset in its child environment while the final summary line preserves "Ran " and "  ok   == 11–16." and includes "(start load "
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [QGCCH-EC-01] [Tier C - Integration] Empty leftover required_outputs directory or broken symlink triggers required_output_missing on both lookup and store
Given a temporary git worktree with a cache entry declaring "required_outputs: ['pkg', 'target/out.wasm']" where "pkg/" exists as an empty directory (or "target/out.wasm" is a dangling symlink)
When "_capability_cache.store()" is called after a simulated command that failed to populate "pkg/", and "_capability_cache.lookup()" is called against a pre-existing cache record when "pkg/" in the target worktree is an empty directory
Then "store()" returns "stored" equal to False with "reason" equal to "required_output_missing"
And "lookup()" returns "hit" equal to False with "reason" equal to "required_output_missing"

Scenario: [QGCCH-EC-02] [Tier C - Integration] Exact Decimal ROUND_FLOOR preserves 0.29 and 0.57 IEEE-754 boundaries while truncating 89.02999999999999 and 1761/1978 to 89.02% and formatting 2-decimal breach diagnostics
Given coverage line counts "(29, 100)", "(57, 100)", and "(1761, 1978)" (`89.029322...%`) plus float/string inputs `0.29` (`0..1` baseline ratio), `"57.00"`, and `89.02999999999999` evaluated by "check_diff_coverage.py" and "--write-package-floors"
When "truncate_pct_from_counts(29, 100)", "truncate_pct_from_counts(57, 100)", "truncate_pct('57.00')", "truncate_pct(89.02999999999999)", baseline scaling of float `0.29` and `0.57`, "--write-package-floors floors.json" on "(1761, 1978)", and a floor check comparing "(1761, 1978)" against floor "0.8903" execute
Then "(29, 100)" and baseline `0.29` yield exact "29.0" / "0.2900" (never "28.99"), "(57, 100)" and baseline `0.57` yield exact "57.0" / "0.5700" (never "56.99"), and both `89.02999999999999` and "(1761, 1978)" truncate to "89.02" and write "0.8902" in "floors.json" (never "89.03" or "0.8903")
And evaluating "(1761, 1978)" against a "89.03%" floor fails with a two-decimal diagnostic containing "89.02%" and "89.03%" rather than "89.0% is below floor 89.0%"

Scenario: [QGCCH-EC-03] [Tier C - Integration] --package-floors rejects rounded-up floor exceeding truncated baseline while permitting intentionally lowered floors
Given package floor JSON A declaring `{"packages": {"core": {"floor": 0.8903, "baseline": 0.89026}}}` and package floor JSON B declaring `{"packages": {"core": {"floor": 0.8800, "baseline": 0.89026}}}`
When "check_diff_coverage.py" loads JSON A and JSON B against a matching Cobertura/LCOV coverage report covering package "core" at 90.00%
Then JSON A exits with code 2 ("BlockedError") printing "exceeds truncated baseline (89.02%)"
And JSON B exits with code 0 ("PASS") enforcing floor 88.00%

Scenario: [QGCCH-EC-04] [Tier C - Integration] Two-tier SIGKILL classifier never masks rc=1 assertion tracebacks quoting signal-9 signatures on a < 10 GiB host and ignores concurrent unrelated-PID rule_b_critical entries
Given simulated low free disk (`4.5 GiB` via `statvfs`) under memory pressure (`memorystatus_level = 20`) alongside a `d3nexus-oom-guard.jsonl` file containing a concurrent `kill_rule_b` (`rule: "rule_b_critical"`, `pid: 9999`, `pgid: 9999`, `killed_pids: [9999]`, `command: "cargo test"`) entry with no PID/PGID or `repo_root` match to `child_pid=4242`
When "_host_heavy_semaphore.classify_host_pressure_sigkill()" evaluates (a) a failed pytest run (`returncode=1`, `child_pid=4242`) whose traceback prints both `AssertionError: assert sig == signal.SIGKILL` and `E AssertionError: expected (signal: 9, SIGKILL: kill) in stderr` on that 4.5 GiB host, and (b) `returncode=-9` (`child_pid=4242`) on a healthy 40.0 GiB free-disk host while the concurrent unrelated `pid=9999` `"cargo test"` `rule_b_critical` entry sits within `+-1s`
Then case (a) returns None so both bare and quoted-signature assertion failures stay a product "FAIL" (never "BLOCKED")
And case (b) returns None so a concurrent unrelated-victim `rule_b_critical` kill on a healthy disk host never misclassifies `child_pid=4242` as "BLOCKED"

Scenario: [QGCCH-EC-05] [Tier C - Integration] Outer --host-memory-gate and D3NEXUS_HOST_* overrides do not leak into child capabilities and memory_pressure host_busy emits 1-run escalation guidance
Given "verify_polyglot_registry.py" invoked with "--host-memory-gate 4" (or "D3NEXUS_HOST_MEMORY_GATE=4" and "D3NEXUS_HOST_LOAD_MAX=0.85") running a capability script that inspects "os.environ", alongside a simulated memory-pressure level 2 block vs a load-ratio block
When the capability executes in the first run and the two blocked runs format their provider check summaries
Then the child capability observes "D3NEXUS_HOST_MEMORY_GATE", "D3NEXUS_HOST_LOAD_MAX", and "D3NEXUS_HOST_LOAD_WAIT" absent from "os.environ", and "tests/test_gfhs_fast_path_and_runner.py" passes with structural re-entrancy assertions and host-gate defaults pinned to "0"
And the memory-pressure block summary includes "[top RSS:" and "stop after 1 blocked run and ask Role 1.0", while the load-ratio block summary ends with "retry when the host is idle"

Scenario: [QGCCH-EC-06] [Tier C - Integration] scripts/verify.sh --host-load-gate exits 75 without caching when overloaded and bypasses automatically under nested VERIFY_SH_ACTIVE=1 or held heavy slot
Given a synthetic "scripts/verify.sh --host-load-gate" invocation configured with "D3NEXUS_VERIFY_HOST_LOAD_MAX=0.01" and "D3NEXUS_VERIFY_HOST_LOAD_WAIT=0" on an active host
When invoked (a) as a top-level outer command with "VERIFY_SH_ACTIVE" unset and "D3NEXUS_HEAVY_SLOT_HELD_DIR" unset, (b) with inherited "VERIFY_SH_ACTIVE=1", and (c) with non-empty "D3NEXUS_HEAVY_SLOT_HELD_DIR"
Then outer invocation (a) exits with code 75, prints "BLOCKED: host_busy" to stderr, and does not write ".verify_tests_tree_cache"
And nested invocations (b) and (c) bypass the load gate, unset "D3NEXUS_VERIFY_HOST_LOAD_MAX" and "D3NEXUS_VERIFY_HOST_LOAD_WAIT" for child processes, and exit with code 0
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [QGCCH-ST-01] [Tier C - Integration] aggregate_quality_results rolls up NOT_APPLICABLE providers deterministically and renders cache_hit counts plus ## Check Details
Given three aggregation fixtures: (1) required provider "py" with `lint=PASS (cache_hit: reused PASS from abc1234)` and `diff_cov=NOT_APPLICABLE`, (2) required provider "dart" where every check is `NOT_APPLICABLE`, and (3) required provider "py" `PASS` alongside optional provider "rust" (`required=False`) where every check is `NOT_APPLICABLE`, plus a fourth fixture where "py" fails sub-checks `ratchet` and `type_check`
When "aggregate_quality_results.aggregate_results()" and "render_executive_report()" evaluate all four fixtures
Then fixture (1) yields overall "PASS" with Providers Summary Checks cell `"2 (1 cache_hit)"` and a "## Check Details" table listing both `lint` (`cache_hit`) and `diff_cov` (`NOT_APPLICABLE`)
And fixture (2) yields overall "BLOCKED" (`Required provider 'dart' has only NOT_APPLICABLE checks`), fixture (3) yields overall "PASS", and fixture (4) names `ratchet` and `type_check` in both `decision_trace` and "## Check Details"

Scenario: [QGCCH-ST-02] [Tier C - Integration] classify_host_pressure_sigkill transitions genuine signal-9 and Cargo SIGKILL exits under OOM-guard rule_b_critical or low swap disk to host_low_swap_disk
Given a temporary OOM-guard audit log containing a `kill_rule_b` (`rule: "rule_b_critical"`, `swap_free_gb: 4.4`) entry matching child PID 4242 and repo path within `+-5s`
When "_host_heavy_semaphore.classify_host_pressure_sigkill()" evaluates (1) `returncode=-9` matching PID 4242, (2) Cargo `returncode=101` with stderr `"error: could not compile demo (signal: 9, SIGKILL: kill)"` on an auditless `4.8 GiB` free-disk host under memory pressure (`memorystatus_level = 20`), and (3) `returncode=137` matching a `kill_tier1` RAM entry on a `40.0 GiB` free-disk host
Then cases (1) and (2) return `code == "host_low_swap_disk"` with cleanup guidance mentioning `d3nexus worktree-gc` and `target/debug/incremental`
And case (3) returns `code == "host_oom_guard_kill"` naming the OOM-guard rule

Scenario: [QGCCH-ST-03] [Tier C - Integration] verify_polyglot_registry keeps NOT_APPLICABLE out of capability cache, writes and certifies gate4_receipt.json on mixed PASS+NOT_APPLICABLE, and maps exit 75 and OOM SIGKILL to BLOCKED
Given a clean polyglot git repository with capability cache enabled and a valid negative-proof receipt fixture where `core:lint` exits 0 (`PASS`) and `core:diff_cov` exits 0 printing `"NOT_APPLICABLE: diff=n/a (0 measurable lines in scope)"`, plus separate runs where a capability exits 75 (`EX_TEMPFAIL`) or exits `-9` with a PID-matched `rule_b_critical` `d3nexus-oom-guard.jsonl` entry
When `verify_polyglot_registry.py --execute --profile epic --compact` runs first on the mixed repo followed by a separate `verify_polyglot_registry.py --mark-gate4-complete` call, and `--execute --compact` runs on the exit-75, OOM-SIGKILL, and all-`NOT_APPLICABLE` optional-provider repos
Then the mixed `--execute` run yields overall `"PASS"`, writes `gate4_receipt.json` with `"status": "PASS"`, prints `GATE_NOT_APPLICABLE: core:diff_cov`, stores `core__lint.json` in the capability cache while never creating `core__diff_cov.json`, passes `validate_provider_result` (including `type="applicability"` evidence when all checks of a provider are `NOT_APPLICABLE`), and the subsequent `--mark-gate4-complete` call exits 0 stamping `"gate4_complete": true`
And both the exit-75 run (`code="host_busy"`) and the OOM-SIGKILL run (`code="host_low_swap_disk"`) yield overall `"BLOCKED"` (exit code 2) instead of `"FAIL"`

Scenario: [QGCCH-ST-04] [Tier C - Integration] pytest spawns_full_suite marker deselects full-suite-spawning acceptance tests without editing test_token_throttling_acceptance.py and guards live OHK full-suite runs with a heavy slot
Given `tests/conftest.py` defining `FULL_SUITE_SPAWNING_TESTS` for `tests/test_ohk_docs_and_acceptance.py` and `tests/test_token_throttling_acceptance.py` and `test_ohk_docs_and_acceptance.py:verify_sh_full_result`
When `python3 -m pytest --collect-only -q -m "not spawns_full_suite" tests/test_ohk_docs_and_acceptance.py tests/test_token_throttling_acceptance.py` runs, and `verify_sh_full_result()` executes with `VERIFY_SH_ACTIVE` unset and a mocked `subprocess.run` under `D3NEXUS_LOCK_DIR` (`D3NEXUS_HEAVY_QUALITY_SLOTS=1`)
Then collection deselects the `spawns_full_suite` acceptance tests in both files while `git diff -- tests/test_token_throttling_acceptance.py` remains empty
And `verify_sh_full_result()` acquires `heavy_quality_slot_1.lock` and passes `D3NEXUS_HEAVY_SLOT_HELD_DIR` into the spawned `verify.sh` environment
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [QGCCH-AR-01] [Tier C - Integration] All 6 stack quality schemas and check-quality.schema.json validate required_outputs and optional base_ref while rejecting unsafe paths
Given all 6 `skills/*-quality-check/resources/schemas/*-quality.schema.json` files, all 6 `validate_<stack>_quality.py` CLIs, `check-quality.schema.json`, and `validate_quality_contract.py`
When manifests containing valid `capability_cache.build.required_outputs: ["dist/app.wasm", "pkg"]` and `check_quality.json` containing `"base_ref": "develop"` are validated, followed by manifests containing `"../outside"`, `"pkg/*.wasm"`, or `"base_ref": "bad ref"`
Then all 6 stack validators and `validate_registry()` return `"PASS"` on the valid manifests and registry
And every validator rejects `"../outside"` and `"pkg/*.wasm"` with `invalid_capability_cache` (`BLOCKED`), and `validate_registry()` rejects `"base_ref": "bad ref"` with `invalid_base_ref` (`BLOCKED`)

Scenario: [QGCCH-AR-02] [Tier C - Integration] scripts/host_tuning.py run_bench holds a host heavy capability slot across benchmark rounds and exports D3NEXUS_HEAVY_SLOT_HELD_DIR to children
Given `D3NEXUS_LOCK_DIR` pointing to `tmp_path / "locks"` with `D3NEXUS_HEAVY_QUALITY_SLOTS=1` and a custom `runner` callback passed to `scripts/host_tuning.py:run_bench`
When `host_tuning.run_bench(..., runner=probe_runner)` executes two benchmark candidates while `probe_runner` inspects the JSON lock metadata inside `heavy_quality_slot_1.lock` in `D3NEXUS_LOCK_DIR` and `env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR")`
Then `heavy_quality_slot_1.lock` holds valid JSON metadata with `provider_id == "host_tuning"` and `capability == "bench"` throughout every `probe_runner` call (and `run_bench` also works cleanly when `slot_count == 0` yields `slot_idx is None`), `D3NEXUS_HEAVY_SLOT_HELD_DIR` equals `str((tmp_path / "locks").resolve())` in `env`, and the slot lock is released cleanly when `run_bench` returns

Scenario: [QGCCH-AR-03] [Tier C - Integration] Updated quality, coverage, verifier, designer, and parallel-dispatch skill/reference docs codify all C2b contracts and pass check_document.py
Given `skills/quality_check/SKILL.md`, `skills/quality_check/references/gate4-speed-guide.md`, `skills/quality_check/references/executive-report-format.md`, `skills/python-quality-check/SKILL.md`, `skills/dev-implementation/references/gate4-semantic-integrity.md`, `skills/dev-designer/references/design-risk-sections.md`, and `skills/dispatching-parallel-agents/SKILL.md`
When their contents are verified for `--plan`, `--no-cache`, `--base-ref`, `required_outputs`, `--write-package-floors`, unmasked ratchet verification, `<base_ref>...HEAD` git-history failure attribution, `.devtool/state/` `quality_active.json` sentinel exclusions, and `-m "not spawns_full_suite"`, and `check_document.py` runs across all 7 files
Then every required operational rule and CLI flag is documented accurately and `check_document.py` exits with code 0 (`0 findings`)

Scenario: [QGCCH-AR-04] [Tier C - Integration] scripts/verify.sh isolates Section 55 at the tail of SUITES with all 5 QGCCH integration suites and passes --static-only
Given `scripts/verify.sh` registering Section `"55"` at the tail of `SUITES`
When `SUITES` entries for Section `"55"` are parsed and `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` executes
Then Section `"55"` registers `tests/test_qgcch_cache_and_contract_provenance_integration.py`, `tests/test_qgcch_coverage_and_executive_report_integration.py`, `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`, `tests/test_qgcch_polyglot_runner_integration.py`, and `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` (with `test_qgcch_verify_docs_and_e2e_acceptance_integration.py` smoke-eligible `"True"`) isolated cleanly at the tail of `SUITES`
And `verify.sh --static-only --quiet` exits with code 0
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [QGCCH-FR-01] [Tier C - Integration] Contract validation errors surface installed d3nexus kit version and schema path provenance
Given `plugin.json` declaring `"name": "d3nexus"` and `"version"` at the kit root and a malformed `.agents/quality/python-quality.json` (plus a malformed `.agents/quality/check_quality.json`)
When `validate_python_quality.py` and `validate_quality_contract.py` validate the malformed files in both JSON and text CLI modes
Then JSON output includes `kit_provenance` with `name == "d3nexus"`, `version` matching `plugin.json`, and `schema` naming the relative `.schema.json` path
And text CLI output includes `[kit=d3nexus@<version>, schema=` on the non-`PASS` status line while valid `PASS` runs remain unchanged

Scenario: [QGCCH-FR-02] [Tier C - Integration] _to_exact_decimal rejects NaN, Infinity, and malformed floor values with BlockedError before Decimal quantize
Given `--package-floors` JSON fixtures containing `"floor": "NaN"`, `"floor": "Infinity"`, `"baseline": "-Infinity"`, and `"floor": "not-a-number"`, plus direct `_to_exact_decimal(float("nan"))` and `_to_exact_decimal(float("inf"))` calls
When `check_diff_coverage.py` evaluates each malformed fixture and `_to_exact_decimal()` is called on non-finite floats and strings
Then every case raises `BlockedError` (CLI exit code 2) with `"Invalid"` / `"non-finite"` in the message and never raises an uncaught `decimal.InvalidOperation` traceback

Scenario: [QGCCH-FR-03] [Tier C - Integration] FakeOllama records non-streaming requests before Content-Length flush under 100-iteration concurrency and _snapshot_directory ignores transient quality_active heartbeats
Given `FakeOllama` from `skills/dev-implementation/resources/scripts/test_local_review.py` serving 100 rapid `local_review.probe()` requests alongside streaming timeout probes, and `_snapshot_directory` from `tests/test_kfhm_charter_mobile_globs_integration.py` snapshotting a state directory while a background writer mutates `quality_active.json`, `.quality_active.lock`, `worker.lock`, `atomic.tmp`, and `.tmp-state`
When the 100 `local_review.probe()` calls immediately index `fake.requests[-1]` upon return and `_snapshot_directory` compares pre- and post-heartbeat snapshots
Then all 100 `probe()` iterations find `fake.requests` already populated with zero `IndexError` failures (and `TestLocalReview` passes completely)
And `_snapshot_directory` produces identical pre- and post-snapshots while still detecting any mutation to non-excluded state files (such as `active_epic.md`)

Scenario: [QGCCH-FR-04] [Tier C - Integration] verify_polyglot_registry fails closed with BLOCKED unresolved_base_ref on ambiguous dual trunks and emits BRANCH_HISTORY_HINT and KIT_PROVENANCE_HINT on failures
Given (a) a local git repository containing both `refs/heads/main` and `refs/heads/develop` with no `--base-ref`, no `base_ref` config, and no `origin/HEAD`, and `HEAD` on `main`, and (b) a feature branch modifying `pkg/calc.py` whose failing test output references `pkg/calc.py` and `_resolve_d3nexus_kit` / `D3NEXUS_KIT`
When `verify_polyglot_registry.py --execute --compact` runs on repository (a) and on repository (b) (`--base-ref main`)
Then repository (a) returns `"status": "BLOCKED"` with finding code `"unresolved_base_ref"` and `kit_provenance` before executing any capability subprocess
And repository (b) emits `"GATE_FAIL:"` followed by `"BRANCH_HISTORY_HINT:"` naming `pkg/calc.py` and `"KIT_PROVENANCE_HINT:"` naming `d3nexus@<version>`
```
