# Manual Smoke Walkthrough Checklist: Quality Gate Cache Coverage And Host Load

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | worktree A materializes "build/report.json", "target/bindings.wasm", and "pkg/index.js" and calls "_capability_cache.store()", and fresh linked worktree "wt_b" (where "target/bindings.wasm" and "pkg/" do not exist) calls "_capability_cache.lookup()" first before building and a second time after creating "target/bindings.wasm" and "pkg/index.js" | the first "lookup()" in "wt_b" returns "hit" equal to False and "reason" equal to "required_output_missing" without writing "build/report.json" into "wt_b" |
| 2 | CLI / Workspace Root | "_capability_cache.peek()" executes against "wt_ready" and "wt_cold" for the first entry and against "wt_ready" for the "key_commands" entry | "peek()" on "wt_ready" returns "would_hit" equal to True and "reason" equal to "hit", "peek()" on "wt_cold" returns "would_hit" equal to False and "reason" equal to "required_output_missing", and "wt_ready/build/out.txt" and "wt_cold/build/out.txt" remain absent on disk |
| 3 | `check_diff_coverage.py coverage/lcov.info --diff-base main --source-ext .dart --min-diff-coverage 90` | "check_diff_coverage.py coverage/lcov.info --diff-base main --source-ext .dart --min-diff-coverage 90" runs in "--json" and text modes without "--min-coverage", and runs in "--json" and text modes with "--min-coverage 80" | the diff-only invocations exit with code 0, JSON "status" equals "NOT_APPLICABLE", "diff_coverage_pct" is null, "not_applicable_reason.code" equals "scope_unmodified", "unmeasured_source_files" contains "scripts/helper.py", and text output starts with "NOT_APPLICABLE: diff=n/a" (never "diff=100.0%") |
| 4 | CLI / Workspace Root | "_host_heavy_semaphore.wait_for_host_capacity()" exhausts a 0s wait budget on memory pressure, and separately exhausts a 0s wait budget on "load_ratio" (load 16.0 on 8 CPUs, memory gate 0) | the memory-pressure run raises "HostBusyError" with "kind" equal to "memory_pressure", "top_rss[0]" equal to "node(pid=410, 2000MB)", and "reason" containing "[top RSS: node(pid=410, 2000MB), rust-analyzer(pid=512, 1000MB)" |
| 5 | `git init -b develop` | "verify_polyglot_registry.py" resolves "base_ref" without "--base-ref" in cases (2) through (5), with "--base-ref" in case (1), and runs "--rebind-if-code-unchanged" on a metadata commit whose "gate4_receipt.json" recorded "base_ref: 'develop'" | cases (1), (2), (3), and (5) resolve "custom-trunk", "develop", "release/v1", and "develop" respectively, malformed "contract_map.json" falls through without "JSONDecodeError", step (4) selects "origin/develop" when local "develop" is behind and "develop" when local "develop" is ahead, and "--rebind-if-code-unchanged" rebinds cleanly using "develop" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
