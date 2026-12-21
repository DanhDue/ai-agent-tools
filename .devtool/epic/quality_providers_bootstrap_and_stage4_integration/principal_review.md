# Principal Review: quality_providers_bootstrap_and_stage4_integration

## Round 1

- **Date**: 2026-12-21T06:39:02Z
- **SHA**: 6aff10e55bf91c1584c7f6d8f73f2b03a5b9f70e
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The #2338 disk/profraw preflight and the validator half of #2444 are wired into validate_flutter_quality.run_capabilities() and a new run_preflight(), but no production path calls either (Gate 4 only calls validate_<platform>_config), so the tests pass while Gate 4 behaviour stays the same.
- **Raw log**: `build/reviews/quality_providers_bootstrap_and_stage4_integration_principal_round1_6aff10e.raw.log`

### Red-Team Top-3 Risks

1. Page-scoped stylesheet findings cannot be suppressed by the repo-wide base-ref filter, and Jinja/Astro layout inheritance creates false orphaned_class FAILs that no scenario covers.
2. sweep_stale_rust_profiles misses nested .cargo-lock files (triple and llvm-cov-target directories), deletes target/criterion baselines and ignores D3NEXUS_WARM_SWEEP=0; the 25 GiB size trigger re-warms on every bootstrap while target stays large.
3. During an unresolved --strategy merge conflict, verify-tier reports noop (a stale verdict), and the new 12 GiB default makes pinned run_capabilities tests depend on host disk (16.3 GiB free measured).

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | quality_providers_bootstrap_and_stage4_integration.md:Module Contracts and Interfaces §2-§3 | run_capabilities() in validate_flutter_quality.py is reachable only from tests (main L516-588 does not call it; verify_polyglot_registry.py L2615-2640 only calls validate_<platform>_config and runs commands itself), and the new Android/iOS run_preflight has no caller, so the #2338 disk/profraw guard and the #2444 validator hook never run in Gate 4. Proposed: have Role 1.0 choose between adding a sibling-sequenced task that calls the preflight from execute_provider in verify_polyglot_registry.py (coordinated with Batch 2C) or dropping the run_capabilities hooks from scope; add a Verification row that drives execute_provider on a Flutter manifest; correct the Goals and the Shipped Announcement. | fixed in 851a3dbc |
| 2 | Important | task_01_web_harness_and_ui_audit.md:Decisions Already Made (LCD-1) | _filter_preexisting_base_findings (audit_ui_state_and_styles.py L695-702) suppresses orphaned_class only when cls is not in the repo-wide base_defined_classes, so a page-scoped finding for a class defined in a non-linked sheet can never be suppressed and every edit to a legacy page produces new FAILs. Proposed: make base filtering use the page's linked-sheet scope at base_ref (or skip suppression of page-scoped findings by scope type) and add an AR-01 fixture with a pre-existing page-scoped orphan. | fixed in 851a3dbc |
| 3 | Important | quality_providers_bootstrap_and_stage4_integration.md:Least-Confident Decisions LCD-1 | the If-wrong case (a Jinja extends child or Astro layout child that links one sheet and inherits others) has no Stop condition, rollback or Verification row, yet it is a common pattern. Proposed: apply page scoping only to full documents (containing <html or a doctype, and no {% extends, <slot or Layout wrapper), otherwise fall back to repo-wide; add an ST-01 negative fixture for an extends child. | fixed in 851a3dbc |
| 4 | Important | task_01_web_harness_and_ui_audit.md:Decisions Already Made | "skip matched phrases in REDUPLICATIVE_ALLOWLIST" applied to the existing first-match search() (L530-535, L885-888) hides a later real duplicate on the same line (probe: "luôn luôn và mãi mãi hello hello" returns luôn first). Proposed: require finditer and report the first match that is not allowlisted, in both _duplicate_phrase_counts and audit_text_truncation_and_overflow, and put the EC-01 fixture's duplicates on one line. | fixed in 851a3dbc |
| 5 | Important | task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md:Decisions Already Made (LCD-2) | sweep_stale_rust_profiles checks only <candidate>/.cargo-lock, but Cargo locks target/<triple>/<profile>/.cargo-lock and target/llvm-cov-target/debug/.cargo-lock; it would also evict target/criterion baselines; and it is not gated on D3NEXUS_WARM_SWEEP=0/dry-run, while AR-03 tests only a direct lock. Proposed: flock every .cargo-lock up to depth 2 under each candidate, add a denylist (criterion, plus any directory without a .cargo-lock or .fingerprint), honour sweep_mode, and add an AR-03 nested-lock fixture. | fixed in 851a3dbc |
| 6 | Important | task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md:Decisions Already Made | the size trigger in maybe_trigger_warm_base, called synchronously from bootstrap-seed (_worktree_storage.py L4340), has no hysteresis because the stamp records only sha and finished_at, so a target still over 25 GiB after the sweep starts a full cargo warm on every bootstrap, and below the threshold the walk is a full traversal every time. Proposed: record a size_checked_at/target_bytes marker in the stamp and fire the size trigger at most once per stamp SHA, with a Verification row asserting no respawn after a size-triggered warm. | fixed in 851a3dbc |
| 7 | Important | task_02_pool_mounts_and_mobile_providers.md:Decisions Already Made | run_capabilities gets a default 12 GiB host-disk gate before test/coverage, but the pinned tests test_v142_quality_providers.py L648-760 run those capabilities against the real host disk (16.3 GiB free measured), so the regression suite depends on host state. Proposed: leave the gate off by default in run_capabilities (enable it from the CLI or registry entry) or reuse check_disk_budget (_worktree_storage.py L837) with its D3NEXUS_DISK_MIN_GB override, and fix the Pinned Existing-Test Audit row. | fixed in 851a3dbc |
| 8 | Important | bdd_scenarios.md:QPBS-HP-02 and HLD Module Contracts §2 | scaffold_quality_manifest.scaffold_repository() and build_registry_manifest() do not exist (the real functions are scaffold_quality_manifests L1064, build_registry_data L1037 and build_pool_mounts L1011), and _STACK_POOL_MOUNTS is typed dict[str, list[dict[str, str]]] (L73), so adding optional True fails the mypy step in V4. Proposed: rename the symbols in the BDD scenario, the HLD and task_02, and widen the _STACK_POOL_MOUNTS annotation to dict[str, list[dict[str, Any]]]. | fixed in 851a3dbc |
| 9 | Important | task_04_stage4_integration_conflicts_and_sdd.md:Decisions Already Made (LCD-3) | cmd_verify_tier (L449), cmd_preflight (L330) and cmd_land (L480) guard only rebase_in_progress(), so during an unresolved --strategy merge conflict HEAD equals backup/<branch> and verify-tier returns noop, telling the caller to keep the existing verdict. Proposed: add merge_in_progress() refusals to verify-tier and land, report merge-in-progress in preflight, and add an FR-04 step asserting verify-tier refuses mid-merge. | fixed in 851a3dbc |
| 10 | Important | task_02_pool_mounts_and_mobile_providers.md:Decisions Already Made | sweep_stale_profraw(root_path) with a 30 s minimum age prunes only .git, .worktrees and node_modules, while the registry runs providers in parallel threads (verify_polyglot_registry.py L3322), so once wired in it would delete a concurrent Rust provider's in-flight target/llvm-cov-target profraw files in Flutter+FFI repos. Proposed: also prune target, build, .dart_tool, Pods and DerivedData, limit the sweep to the provider's own coverage output directories, and run it under the host-heavy semaphore. | fixed in 851a3dbc |
| 11 | Important | task_04_stage4_integration_conflicts_and_sdd.md:Decisions Already Made (sdd-workspace) | the SDD_WORKSPACE override returns the same directory regardless of the plan slug, which brings back the cross-plan stale-ledger misread that sdd-workspace's header was written to prevent, and SKILL.md would tell users to export it for the whole session. Proposed: treat SDD_WORKSPACE as the base directory and append /<slug>, and state in SKILL.md that writes anchored in the main checkout fall outside a worktree session's working directory. | fixed in 851a3dbc |
| 12 | Minor | task_01_web_harness_and_ui_audit.md:Decisions Already Made | adding *.js/*.ts to full-scan orphaned-class discovery is not in the spec or HLD, and CLASS_REF_PATTERN has no word boundary (a variable like subclass = 'x' matches). Proposed: add this to HLD §1, exclude *.min.js and vendor/public directories, and prefix the pattern with a word boundary. | fixed in 851a3dbc |
| 13 | Minor | quality_providers_bootstrap_and_stage4_integration.md:Module Contracts §4 | the off-board scan is limited to .devtool/state/*.md, which makes the quality_active.json/review_runtime.json/*.lock exclusions moot and contradicts the spec's "non-sentinel state files", so QPBS-EC-05 cannot fail. Proposed: pick one glob, then align the spec, HLD, task_04 and EC-05. | fixed in 851a3dbc |
| 14 | Minor | 2026-12-21-quality-providers-bootstrap-and-stage4-integration-design.md:§2.2 L112, L115 and §2.3 L129 | the approved spec still contains unresolved working notes ("wait — let's check existing tests!", "No: default…", "default 0.0 disabled unless set, or 25.0"). Proposed: replace them with the decisions the HLD made. | fixed in 851a3dbc |
| 15 | Minor | quality_providers_bootstrap_and_stage4_integration.md:Impact Analysis | line citations have drifted (EXCLUDED_DIRS L32-45, CLASS_REF_PATTERN L56, _duplicate_phrase_counts L526, validate_pool_mounts L130, Flutter run_capabilities tests at test_v142 L648-760), and spec §4's 30 s profraw floor contradicts the HLD passing min_reap_age_seconds through. Proposed: re-cite against the base commit and state the floor in one place. | fixed in 851a3dbc |
| 16 | Minor | task_04_stage4_integration_conflicts_and_sdd.md:Files | finishing-a-development-branch/SKILL.md (which should document --strategy merge, now recommended by preflight) and quality_check/references/provider-registry-contract.md (which should document forbidden_symlink_pool_mount) are not in any task's Allowed files. Proposed: add both docs to task_04 and task_02 respectively. | fixed in 851a3dbc |
| 17 | Minor | task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md:Decisions Already Made | the ensure_bindings_flutter.sh hook is placed "after Dart/Melos bootstrap", which skips the CoW-seeded branch (bootstrap_worktree.sh L534), and its failure exit must call _restore_ide_title_before_exit. Proposed: run the hook after the bootstrap if/elif block, inside a guard that restores the IDE title before exiting. | fixed in 851a3dbc |

Raw output:

```text
Position: concerns
Strongest-Objection: The #2338 disk/profraw preflight and the validator half of #2444 are wired into validate_flutter_quality.run_capabilities() and a new run_preflight(), but no production path calls either (Gate 4 only calls validate_<platform>_config), so the tests pass while Gate 4 behaviour stays the same.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-21T06:46:35Z
- **SHA**: 0fb30102de9aa25167c1550f9a005a514e072c27
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Scope**: delta from round 1 (6aff10e)
- **Position**: concerns
- **Strongest-Objection**: The round-1 fix #12 put `vendor` and `public` into the global `EXCLUDED_DIRS`, which drops real stylesheets and whole page trees from every audit, so the web audit now raises false `orphaned_class` FAILs or passes without auditing anything, and no Verification row would notice.
- **Raw log**: `build/reviews/quality_providers_bootstrap_and_stage4_integration_principal_round2_0fb3010.raw.log`

### Red-Team Top-3 Risks

1. Global `public`/`vendor` exclusion removes linked stylesheets and Firebase-style `public/` sites from the UI audit.
2. Full-document page scoping still scopes pages that load extra sheets via interpolated `<link>` hrefs, `{% include %}` or Astro frontmatter imports, and spec L100 still says to skip interpolations.
3. The #2338 Gate-4 preflight stays unwired with no tracked follow-up while the epic claims all 14 observations resolved.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | task_01_web_harness_and_ui_audit.md:Decisions Already Made (and HLD §1 L126) | [NEW_REGRESSION] adding `"vendor"`/`"public"` to the shared `EXCLUDED_DIRS` (used by `_is_excluded` L247-255 for stylesheet, component and base-ref class collection) drops `public/**.css`/`vendor/**.css` classes from `defined_classes` and skips `public/*.html` pages entirely, giving false orphaned_class FAILs or a silent PASS. Proposed: leave `EXCLUDED_DIRS` unchanged except `.next`/`.svelte-kit`/`.nuxt`; apply the `vendor`/`public`/`*.min.js` exclusion only to the new `*.js`/`*.ts` candidate discovery; add an EC-01 fixture where `public/styles.css` defines a class referenced by `src/page.html` and assert 0 findings. | fixed in 9b8de70e |
| 2 | Important | 2026-12-21-quality-providers-bootstrap-and-stage4-integration-design.md:§2.1 L100 and HLD Least-Confident Decisions LCD-1 (task_01 Decisions Already Made) | [INCOMPLETE_FIX #3] the spec still says to ignore template-interpolated hrefs with no full-document restriction, LCD-1's Assumption/If-wrong are unchanged, and a full Jinja page with one literal `<link>` plus a `{{ url_for(...) }}` `<link>` (or `{% include %}` head / Astro frontmatter CSS import) is still page-scoped and flags inherited classes. Proposed: fall back to repo-wide whenever any stylesheet `<link>` href is interpolated or unresolvable, or the document contains `{% include`/`{% import` or an ESM `.css` import; sync spec L100 and LCD-1 (Assumption, If-wrong, Stop condition) to this rule; add an ST-01 fixture for the mixed literal + `url_for` case. | fixed in 9b8de70e |
| 3 | Minor | task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md:Decisions Already Made (maybe_trigger_warm_base) | [INCOMPLETE_FIX #6] below the threshold every `bootstrap-seed` still walks all of `target/` synchronously, and the `target_bytes` written into the stamp is never read. Proposed: when `stamp.sha == head_sha`, compare `stamp.target_bytes` to the threshold instead of walking, and define `D3NEXUS_WARM_TARGET_MAX_GB=0` as "size trigger disabled". | fixed in 9b8de70e |
| 4 | Minor | task_04_stage4_integration_conflicts_and_sdd.md:Decisions Already Made (analyze_epic_conflicts) | scanning all direct `.devtool/state/` text files includes append-only `full_auto_decisions.*.jsonl`, `gate_ledger.jsonl`, `*.pipeline.json`, `*.heartbeat.json` and the target's own `<epic_dir>.md`, giving permanent off-board noise and self-overlap. Proposed: also exclude `*.jsonl`, `*.heartbeat.json`, `*.pipeline.json`, `pending_decision.json`, `full_auto_mode.json`, and `<epic_dir>.md` / on-board epics' state files, and add that negative case to EC-05. | fixed in 9b8de70e |
| 5 | Minor | quality_providers_bootstrap_and_stage4_integration.md:Background L35 | still claims all 14 observations resolved although the #2338 Gate-4 preflight and the #2444 `run_capabilities` hook stay unreachable, the deferred wiring has no tracked owner, and `--preflight` does not say which repo root it checks given the required positional `config_file`. Proposed: mark #2338 as partially resolved, record a follow-up card owned after Batch 2C for wiring in `verify_polyglot_registry.py`, and specify `--preflight --repo-root <path>` (default: the config file's repo). | fixed in 9b8de70e |
| 6 | Minor | bdd_scenarios.md:QPBS-AR-03 | the title promises `D3NEXUS_WARM_SWEEP=0` handling but no Given/Then exercises it (the gate lives in `_warm_locked` L2406). Proposed: add a QPBS-ST-03 step running `warm_base()` with `D3NEXUS_WARM_SWEEP=0` and assert the stale profile survives with `sweep_status == 'disabled'`, or drop the phrase from the AR-03 title. | fixed in 9b8de70e |

Raw output:

```text
Position: concerns
Strongest-Objection: The round-1 fix #12 put `vendor` and `public` into the global `EXCLUDED_DIRS`, which drops real stylesheets and whole page trees from every audit, so the web audit now raises false `orphaned_class` FAILs or passes without auditing anything, and no Verification row would notice.
Verdict: CHANGES REQUIRED
```
