# Fix Plan — Round 2 (Root-Cause Pivot)

- **Epic**: `readiness_packaging_and_contract_parser_hardening`
- **Round**: `2` -> `3` (`--force` authorized by Role 1.0)
- **Target Production File**: `skills/dev-implementation/resources/scripts/check_task_contract.py`
- **Target Test Files**: `tests/test_rpcph_parser_and_cli_flags_integration.py`, `tests/test_rpcph_design_gates_and_rust_grammar_integration.py`
- **Out-of-Scope / Untouched**: `.devtool/epic/**` contracts (`bdd_scenarios.md`, HLD, `task_*.md`), `task_contract.py`, `check_epic_readiness.py`, `package_epic.py`, `scripts/verify.sh`.

## Same-Family Enumeration

Every reader, writer, caller, and handler in each of the four parser/resolver families was audited for Round 2 Rule 4 symmetry:

| Family | Symbol & Location | Role in Family | Symmetry Audit & Action |
|---|---|---|---|
| **1. Cargo Test Target Resolution** | `_parse_cargo_package_name` (`check_task_contract.py:3325-3343`) | Reads `[package].name` from `Cargo.toml` | Keep; reuse `_CARGO_PACKAGE_SECTION_RE` table header parsing consistently |
| **1. Cargo Test Target Resolution** | `_parse_cargo_test_targets` (`check_task_contract.py:1822-1845`) | Reads `[[test]]` `name` and optional `path` | **Redesign**: use `_TOML_SECTION_RE` (`^\[\[?[^\[\]]+\]\]?$`) instead of `line.startswith("[")` (safe around multi-line arrays) and return `dict[str, str \| None]` (`None` = Cargo default `tests/<name>.rs` or `tests/<name>/main.rs`; `str` = normalized explicit path) |
| **1. Cargo Test Target Resolution** | `_parse_cargo_autotests` (`check_task_contract.py:1848-1858`) | Reads `[package].autotests` | **Harden**: parse `[package]` header via `_CARGO_PACKAGE_SECTION_RE` and `autotests = true\|false` |
| **1. Cargo Test Target Resolution** | `_cargo_crates` (`check_task_contract.py:1860-1874`) | Builds repo `_CargoCrate` inventory from `check.tracked` + disk `<crate>/tests/` | **Redesign**: precompute `targets: Mapping[str, tuple[str, ...]]` per `_CargoCrate` uniting explicit `[[test]]` entries with non-overridden auto-discovered `tests/<name>.rs` and `tests/<name>/main.rs` targets (empty when `autotests = false`) |
| **1. Cargo Test Target Resolution** | `_cargo_test_invocation`, `_cargo_flag_values`, `_cargo_test_stem_tokens` (`check_task_contract.py:1925-1963`) | Extracts Cargo `-p`/`--package`, `--exclude`, and `--test` selectors before `--` | **Extend**: preserve `__cargo_test__:<pkg>:<stem>` token shape while also carrying `--exclude` exclusions when present (`!excl1,excl2`) |
| **1. Cargo Test Target Resolution** | `_extract_command_target_tokens` (`check_task_contract.py:1966-1984`) | Extracts target tokens from Verification / live HLD commands | **Fix sibling leak**: when `_cargo_test_invocation(sub)` matches, do not emit Cargo non-path option operands (`--test`, `--bin`, `--example`, `--bench`, `--profile`, `-E`, `--filter-expr`, `--exclude`, and `-p`/`--package` when target-restrictive flags are present) as raw path/glob tokens — prevents `-p cart` (for root `cart/Cargo.toml`) or `--test '*'` from bypassing `_cargo_test_token_covers` via `_target_covers_path` |
| **1. Cargo Test Target Resolution** | `_cargo_test_token_covers`, `_token_covers_caller_test` (`check_task_contract.py:1877-1906`) | Matches `__cargo_test__:<pkg>:<stem>` against `caller_test` (**Finding #1**) | **Redesign**: resolve `selected` crates via `fnmatchcase(crate.name, pkg)` when `pkg` is non-empty (exact or glob `-p 'cart*'`) else all non-excluded `crates`; check `crate.targets` via `fnmatchcase(target_name, stem)`; permit manifestless `**/tests/<stem>.rs` fallback **only** when `not selected` AND `_owning_cargo_crate(norm_caller, crates) is None` |
| **1. Cargo Test Target Resolution** | `_live_hld_command_tokens`, `_is_exempt_device_or_live_caller_test`, `check_regression_coverage` (`check_task_contract.py:1987-2065`) | Downstream callers of `_extract_command_target_tokens` & `_token_covers_caller_test` | Automatically inherit unified resolver |
| **1. Cargo Test Target Resolution** | `_subcommand_runs_rust_crate_unit_tests`, `check_rust_insource_unit_tests` (`check_task_contract.py:3415-3555`) | Enforces `--lib` unit test coverage for `src/*.rs` `#[test]` | Separate concern (in-source unit tests, not integration `[[test]]` targets); keep untouched |
| **2. Static `argparse` Option Arity** | `_option_arity`, `_ArgparseModeler` (`check_task_contract.py:1125-1350`) | Static AST model of `options`, `arity`, `children`, `parents` | Keep intact |
| **2. Static `argparse` Option Arity** | `_unknown_options` (`check_task_contract.py:1476-1503`) | Walks CLI args tracking `values_left` & subparser `node` (**Finding #2**) | **Redesign**: add `_is_option_token(token, node)` matching `argparse._parse_optional` (leading `-` except bare `"-"` or negative numeric literal `-(?:\d+\.?\|\.\d)\d*(?:[eE][+-]?\d+)?` not in `node.options`); when `values_left > 0` encounters an option token or `"--"`, reset `values_left = 0` and validate the token as an option |
| **2. Static `argparse` Option Arity** | `check_kit_script_cli_flags` (`check_task_contract.py:1506-1521`) | Validates Verification rows & `Decisions Already Made` kit commands | Inherits fixed `_unknown_options` and fixed `_script_invocations` |
| **2. Static `argparse` Option Arity** | `task_contract.py:_has_flag_value` (`task_contract.py:790-795`) | Cross-module `check_bdd_traceability.py` flag value check | Already checks `not tail[idx + 1].startswith("-")`; untouched |
| **3. Interpreter Prefix & Script Boundary** | `_drop_inline_code`, `command_paths` (`check_task_contract.py:920-1002`) | Strips inline interpreter code before scanning paths (**Finding #3**) | **Redesign**: delegate to unified `_scan_interpreter_prefix(tokens, interpreter_idx)` driven by `_INTERPRETER_SPECS` per interpreter family (`python`, `shell`, `node`, `deno`, `ruby`, `perl`), including shell `+o`/`-o` and `-e` (`errexit` boolean, not inline code) |
| **3. Interpreter Prefix & Script Boundary** | `_script_invocations` (`check_task_contract.py:1436-1453`) | Extracts `(script_py, args)` for `check_kit_script_cli_flags` | **Fix sibling bug**: replace `next(i for i, tok in enumerate(rest) if not tok.startswith("-"))` with `_scan_interpreter_prefix` so `python3 -W ignore $D3NEXUS_KIT/scripts/dev_config.py --invented` validates `dev_config.py` and `python3 -c "foo.py" --invented` is ignored as inline code |
| **3. Interpreter Prefix & Script Boundary** | `_results_path_operands` (`check_task_contract.py:4479-4496`) | Identifies launched interpreter script in HLD `Integration results:` | **Fix sibling bug**: replace `next(([tok] for tok in program[1:] if not tok.startswith("-")), [])` with `_scan_interpreter_prefix` so `python3 -W ignore scripts/run_all.py` and `bash -o pipefail ./scripts/run_all.sh` identify the wrapper script rather than `"ignore"`/`"pipefail"` |
| **3. Interpreter Prefix & Script Boundary** | `_strip_command_wrappers` (`check_task_contract.py:2227-2256`) | Unwraps `python3 ... -m <tool>` for `_matches_python_cap` | **Align sibling**: use `_scan_interpreter_prefix` when `_interpreter_family(head) == "python"` so `python3 -W ignore -m mypy` unwraps cleanly |
| **3. Interpreter Prefix & Script Boundary** | `_extract_shell_c_script` (`check_task_contract.py:4103-4133`) | Extracts POSIX shell `-c` payload for `verify.sh` warning | Already handles `-o`/`+o` and clustered `-ec`/`-euo`; consistent with `shell` spec |
| **3. Interpreter Prefix & Script Boundary** | `check_epic_readiness.py` (`L922`, `L969`, `L1301`) | Calls `ctc.command_paths(row.command)` for R6 wave order, R6 quiet scripts, and R8 `--baseline` | Automatically inherits fixed `ctc.command_paths` with zero edits to `check_epic_readiness.py` |
| **4. R6 `Integration results:` Operands** | `_results_path_operands`, `check_hld_r6_coverage` (`check_task_contract.py:4479-4526`) | Per-task `--design` R6 `Integration results:` coverage (**Finding #4**) | **Redesign**: replace with `_command_target_operands(tokens, roots=roots, stop_at_arrow=...)` that strips wrapper launchers, uses `_scan_interpreter_prefix` (treating `script_tok` as target iff `_is_test_path(script_tok)` or under `roots`), skips runner subcommands (`pytest`, `playwright test`, `vitest run`, `flutter test`, `cargo nextest run`) and `_RESULTS_NON_TARGET_VALUE_FLAGS` operands (`--junitxml build/out.xml`, `--cov tests/integration`, `-c`, `-o`, etc.), and uses those extracted target operands for **both** `names_a_path` and target coverage matching |
| **4. R6 `Integration results:` Operands** | `check_epic_readiness.py:check_gate4_coverage` (`L992-L1042`) | Epic-level R6 check | Closed PASS in Round 1/2; untouched per Stage 3 target-file boundary |

## Convergence Options

### Option A (Selected) — Unified Domain Resolvers & Per-Interpreter/Runner Tables inside `check_task_contract.py`

1. **Cargo Target Table (`#1`)**: Precompute each tracked crate's exact `{target_name: (repo_rel_path, ...)}` dictionary in `_cargo_crates(check)` from `Cargo.toml` (`[[test]]` + `[package].autotests`) and tracked/on-disk `<crate>/tests/*.rs` + `<crate>/tests/*/main.rs`, excluding overridden target names and explicitly claimed paths. Match named `-p`, wildcard `-p`, and unnamed workspace-wide `--test` (exact or wildcard) strictly against those crate target tables, gating the manifestless `**/tests/<stem>.rs` fallback behind `not selected and _owning_cargo_crate(norm_caller, crates) is None`.
2. **Argparse Option Classifier (`#2`)**: Gate `values_left` consumption in `_unknown_options` with `_is_option_token(token, node)` matching `argparse._parse_optional` (bare `"-"` and negative numbers are values; any other `-...` token resets `values_left = 0` and is validated as an option).
3. **Shared `_scan_interpreter_prefix` + `_INTERPRETER_SPECS` (`#3`)**: Centralize interpreter option-prefix scanning for `python`, `shell`, `node`, `deno`, `ruby`, and `perl` and wire all four `check_task_contract.py` callers (`_drop_inline_code`, `_script_invocations`, `_results_path_operands`/`_command_target_operands`, `_strip_command_wrappers`).
4. **Runner-Aware `_command_target_operands` (`#4`)**: Extract genuine positional test target operands (excluding `-> <report>`, non-test wrapper scripts, and `_RESULTS_NON_TARGET_VALUE_FLAGS` operands) for both `names_a_path` and coverage checks in `check_hld_r6_coverage`.

- **Pros**: Eliminates all four defects and their in-file sibling asymmetries at the architectural root; zero edits outside `check_task_contract.py` and the two Section `"57"` test files; deterministic `O(N)` stdlib implementation.
- **Cons**: Slightly larger refactor inside `check_task_contract.py` (~140 net lines) than one-line point guards.

### Option B (Rejected) — Narrow Point Guards at Each Reported Line

Add `if any(c.autotests ...)` to `if not named:` at `L1895`, `if not token.startswith("-")` at `L1483`, `-W`/`-X`/`-o` special cases at `L932`, and `--junitxml` special case at `L4485`.
- **Rejected because**: Leaves wildcard `--test 'fl*'` crediting overridden conventional paths when `autotests = true`, breaks negative numbers (`--limit -1`), leaves `bash -e -c ...` and `_script_invocations("python3 -W ignore ...")` broken, and fails on `--cov tests/integration` or `-o`/`-c`/`--basetemp` option values in R6.

### Option C (Rejected) — Cross-Module Extraction into `task_contract.py` and `check_epic_readiness.py`

Move new helpers into `task_contract.py` and rewrite `check_epic_readiness.py:check_gate4_coverage`.
- **Rejected because**: Re-opens files that already converged in Round 2 outside the reported findings' locations, expanding diff surface unnecessarily when `check_epic_readiness.py` already delegates `command_paths` directly to `check_task_contract.py`.

## Before/After Trace

### Finding #1 — Cargo `--test <stem>` Manifest-Aware Target Resolution

- **Setup**: `crates/cart-core/Cargo.toml` defines `name = "cart"`, `[[test]] name = "flow", path = "it/flow.rs"`. Both `crates/cart-core/tests/flow.rs` (dead conventional path) and `crates/cart-core/it/flow.rs` (real target) exist on disk.
- **Case 1A (Unnamed `-p`, `autotests = false` or `true`, command `cargo test --test flow`, caller `crates/cart-core/tests/flow.rs`)**:
  - **Before**: `pkg = ""` -> `named = []` -> `if not named:` appends `**/tests/flow.rs` -> `_glob_matches("**/tests/flow.rs", "crates/cart-core/tests/flow.rs") == True` (false-positive PASS).
  - **After**: `cart.targets == {"flow": ("crates/cart-core/it/flow.rs",)}` (`"flow"` in `explicit` blocks inferred `tests/flow.rs`). `pkg = ""` selects `selected = [cart]`; `matched_paths = ["crates/cart-core/it/flow.rs"]`; `_owning_cargo_crate("crates/cart-core/tests/flow.rs", crates) == cart` blocks fallback -> returns `False` (missing caller reported).
- **Case 1B (Named wildcard `--test 'fl*'`, `autotests = true`, command `cargo test -p cart --test 'fl*'`, caller `crates/cart-core/tests/flow.rs`)**:
  - **Before**: `stem = "fl*"`; `"fl*" not in crate.tests` is `True` -> appends `crates/cart-core/tests/fl*.rs` -> matches `crates/cart-core/tests/flow.rs` -> `True` (false-positive PASS).
  - **After**: `cart.targets` is built before matching `--test`: `inferred_name = "flow"` is excluded because `"flow" in explicit`. If `crates/cart-core/tests/flat.rs` also exists, `cart.targets == {"flow": ("crates/cart-core/it/flow.rs",), "flat": ("crates/cart-core/tests/flat.rs",)}`. Matching `fnmatchcase(target_name, "fl*")` yields `["crates/cart-core/it/flow.rs", "crates/cart-core/tests/flat.rs"]` -> `tests/flow.rs` is `False`, while `it/flow.rs` and `tests/flat.rs` are `True`.
- **Case 1C (Root crate `cart/Cargo.toml` with `-p cart --test flow` or `--test '*'`)**:
  - **Before**: `_extract_command_target_tokens` emitted raw `"cart"` and `"*"`, so `_target_covers_path("cart", "cart/tests/flow.rs")` returned `True` even when `autotests = false`.
  - **After**: `_extract_command_target_tokens` skips Cargo non-path flag operands on `_cargo_test_invocation(sub)` subcommands and relies on `__cargo_test__:cart:flow` / `__cargo_test__:cart:*` -> `False` when `autotests = false`.

### Finding #2 — Argparse Option-Value Consumption

- **Case 2A (`dev_config.py --project-root --invented status --json`)**:
  - **Before**: `--project-root` sets `values_left = 1`; next token `--invented` hits `if values_left: values_left -= 1; continue` and is silently swallowed -> returns `[]` (false-negative PASS).
  - **After**: `--project-root` sets `values_left = 1`; on `--invented`, `_is_option_token("--invented", node)` is `True` -> resets `values_left = 0`, checks `--invented` against root `node.options`, appends `("--invented", "")`; next token `status` enters `node.children["status"]`; `--json` validates cleanly -> returns `[("--invented", "")]` (FAIL naming `--invented`).
- **Case 2B (`cli.py --limit -1 status --json` and `dev_config.py --project-root dispatch status --json`)**:
  - **After**: `_is_option_token("-1", node)` is `False` (negative number literal) and `_is_option_token("dispatch", node)` is `False` -> both are consumed as option values, `status` enters the `status` subparser, and `--json` passes with `[]`.

### Finding #3 — Per-Interpreter Option-Prefix Scanning

- **Case 3A (`python3 -W ignore -c "print('a/b/c')"`, `python3 -X dev -c "print('a/b/c')"`, `bash -o pipefail -c "echo a/b/c"`, `bash +o errexit -e -c "echo a/b/c"`, `node -r ./setup.mjs -e "console.log('a/b/c')"`)**:
  - **Before**: `"ignore"`, `"dev"`, `"pipefail"`, `"+o"`, and `./setup.mjs` (or `bash -e` eating `-c`!) terminated `_drop_inline_code` before `-c`/`-e` -> inline payload `"print('a/b/c')"` / `"echo a/b/c"` remained in `tokens_to_scan` -> `command_paths` extracted `'a/b/c'` and failed grounding.
  - **After**: `_scan_interpreter_prefix` consumes `-W ignore`, `-X dev`, `-o pipefail`, `+o errexit`, `-e` (`shell` boolean), and `-r ./setup.mjs` inside the interpreter prefix, then strips `-c`/`-e` inline payload -> `command_paths` returns `[]` (and `["setup.mjs"]` for `node -r ./setup.mjs`).
- **Case 3B (`python3 -W ignore scripts/runner.py -c configs/later.yaml`)**:
  - **After**: `_scan_interpreter_prefix` consumes `-W ignore`, stops at `script_idx = 3` (`scripts/runner.py`), and leaves `-c configs/later.yaml` untouched -> `command_paths` returns `["scripts/runner.py", "configs/later.yaml"]`.
- **Case 3C (Sibling `_script_invocations("python3 -W ignore $D3NEXUS_KIT/scripts/dev_config.py --invented")`)**:
  - **Before**: `idx` picked `"ignore"` -> missed `dev_config.py --invented`.
  - **After**: `scan.script_idx` points to `$D3NEXUS_KIT/scripts/dev_config.py` with `args = ["--invented"]` -> `check_kit_script_cli_flags` reports `--invented`.

### Finding #4 — R6 `Integration results:` Option-Value Exclusion

- **Setup**: HLD sets `Integration test roots: tests/integration/`; Task TIER-C row runs `tests/integration/test_b.py`.
- **Case 4A (`Integration results: python3 -m pytest --junitxml build/out.xml -> build/out.xml`)**:
  - **Before**: `_results_path_operands` returned `["build/out.xml"]` -> `names_a_path = True` -> `test_b.py` failed as uncovered.
  - **After**: `_command_target_operands` unwraps `python3 -m pytest`, sees `--junitxml` in `_RESULTS_NON_TARGET_VALUE_FLAGS`, skips `build/out.xml`, and returns `[]` -> `names_a_path = False` -> `0 problems` (matching `--junitxml=build/out.xml`).
- **Case 4B (`Integration results: python3 -m pytest --junitxml build/out.xml tests/unit/test_a.py -> build/out.xml`)**:
  - **After**: `--junitxml build/out.xml` is skipped, positional `tests/unit/test_a.py` is kept -> `operands = ["tests/unit/test_a.py"]` -> `names_a_path = True` -> `tests/integration/test_b.py` fails as uncovered.
- **Case 4C (`Integration results: python3 -m pytest --cov tests/integration tests/unit/test_a.py -> build/out.xml`)**:
  - **After**: `--cov tests/integration` is skipped as a coverage option value -> `operands = ["tests/unit/test_a.py"]` -> `--cov` path does not falsely satisfy R6 coverage for `tests/integration/test_b.py`.

## Detailed Implementation Specification

### 1. Interpreter Prefix Scanner (`skills/dev-implementation/resources/scripts/check_task_contract.py`)

1. Define `_InterpreterSpec` and `_INTERPRETER_SPECS`:
   - `"python"` (`python`, `python3`, `python3.<n>` via `_PY_INTERPRETER_RE`): `value_flags = {"-W", "-X", "-Q", "--check-hash-based-pycs"}`, `inline_flags = {"-c"}`, `module_flags = {"-m"}`.
   - `"shell"` (`sh`, `bash`, `zsh`, `dash`, `ksh`): `value_flags = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}`, `inline_flags = {"-c"}`, `plus_options = True` (note: `-e`/`+e` is boolean `errexit`, never inline code).
   - `"node"`: `value_flags = {"-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions", "--input-type", "--env-file", "--env-file-if-exists", "--watch-path", "--diagnostic-dir", "--redirect-warnings", "--openssl-config", "--icu-data-dir", "--title"}`, `inline_flags = {"-e", "--eval", "-p", "--print"}`, `repeatable_inline = True`.
   - `"ruby"`: `value_flags = {"-I", "-r", "-C", "-E", "-F", "-K"}`, `inline_flags = {"-e"}`, `repeatable_inline = True`.
   - `"perl"`: `value_flags = {"-I", "-M", "-m", "-F"}`, `inline_flags = {"-e", "-E"}`, `repeatable_inline = True`.
   - `"deno"`: `value_flags = {"-c", "--config", "--import-map", "--lock", "--cert", "--location", "--seed", "--v8-flags"}`, `inline_flags = set()`, `subcommand_inline = "eval"`.
2. Implement `_interpreter_family(token: str) -> str | None` and `_unwrap_launcher_index(tokens: Sequence[str]) -> int` (advancing past leading `VAR=val`, `env` flags `-i`/`-0`/`-u VAR`/`-C DIR`/`-S ...`, `uv run [flags]`, `poetry run [flags]`, `npx [flags]`, `fvm`).
3. Implement `_scan_interpreter_prefix(tokens: Sequence[str], interpreter_idx: int = 0) -> _InterpreterScan` returning `(filtered_tokens, script_idx, module_idx)`:
   - Handle standalone `value_flags` (`idx += 2`, keeping both tokens in `filtered_tokens`) and `--flag=value` / attached short `-Wignore` / `-Xdev` (`idx += 1`).
   - Handle short clusters: in `shell`, `-euo pipefail` (cluster ending in `o`/`O` without `c`) consumes `pipefail`; `-ec 'cmd'` (cluster containing `c` without `o`/`O`) drops `'cmd'` and ends prefix (`script_idx = None`); `-eoc pipefail 'cmd'` keeps `pipefail`, drops `'cmd'`, and ends prefix. In `python`, valueless short cluster ending in `c` (`-uc 'cmd'`) drops `'cmd'` and ends prefix; ending in `m` (`-um pytest`) sets `module_idx = idx + 1` and ends prefix.
   - Handle `module_flags` (`-m <mod>`): sets `module_idx = idx + 1` (keeping `-m` and `<mod>` in `filtered_tokens`) and ends prefix (`script_idx = None`).
   - Handle `inline_flags` (`-c`/`-e`/`--eval`, plus `=payload` forms): omit flag/payload from `filtered_tokens`; if `repeatable_inline` is `False` (`python`, `shell`), append remaining positional args to `filtered_tokens` and stop (`script_idx = None`); if `repeatable_inline` is `True` (`node`, `ruby`, `perl`), set `saw_inline = True` and keep scanning prefix options until `--` or first non-option arg (which is then inline-snippet argv, so `script_idx = None`).
   - Handle `--`: ends prefix; if `not saw_inline` and `idx + 1 < len(tokens)`, `script_idx = idx + 1`.
   - Handle first non-option token (not starting with `"-"`, and not starting with `"+"` when `plus_options`): if `subcommand_inline == token` (`deno eval`), drop `tokens[idx + 1]` as inline code and set `script_idx = None`; else set `script_idx = None if saw_inline else idx` and stop.
4. Wire `_drop_inline_code`, `command_paths` (using `_unwrap_launcher_index` and `_interpreter_family`), `_script_invocations`, and `_strip_command_wrappers` to `_scan_interpreter_prefix`.

### 2. Argparse-Faithful `_unknown_options` (`skills/dev-implementation/resources/scripts/check_task_contract.py`)

1. Add `_NEGATIVE_NUMBER_RE = re.compile(r"^-(?:\d+\.?|\.\d)\d*(?:[eE][+-]?\d+)?$")` and `_is_option_token(token: str, node: _ParserModel) -> bool`:
   - Return `False` if `not token.startswith("-") or token == "-"`.
   - Return `True` if `token == "--" or token.startswith("--")`.
   - Return `True` if `token in node.options or token.split("=", 1)[0] in node.options`.
   - Return `not bool(_NEGATIVE_NUMBER_RE.fullmatch(token))`.
2. In `_unknown_options(model, args)`:
   - When `values_left > 0`: if `not _is_option_token(token, node)`, decrement `values_left -= 1` and `continue`; otherwise set `values_left = 0` and fall through so `token` is processed as `--` terminator or validated as a short/long option.

### 3. Unified Manifest-Aware Cargo Target Resolver (`skills/dev-implementation/resources/scripts/check_task_contract.py`)

1. Update `_CargoCrate` to hold `directory: str`, `name: str`, and `targets: Mapping[str, tuple[str, ...]]`.
2. In `_parse_cargo_test_targets(cargo_toml: Path) -> dict[str, str | None]`: use `_TOML_SECTION_RE = re.compile(r"^\[\[?[^\[\]]+\]\]?$")`; store `posixpath.normpath(path).removeprefix("./")` when `path` is set, else `None`. In `_parse_cargo_autotests`, use `_CARGO_PACKAGE_SECTION_RE` and `^autotests\s*=\s*(true|false)$`.
3. Add `_resolve_cargo_crate_targets(root: Path, directory: str, tracked: set[str], explicit: Mapping[str, str | None], autotests: bool) -> dict[str, tuple[str, ...]]`:
   - Prefix `prefix = f"{directory}/" if directory else ""`.
   - Populate `resolved[name]` from `explicit`: `(posixpath.normpath(f"{prefix}{rel}").removeprefix("./"),)` if `rel is not None` else `(f"{prefix}tests/{name}.rs", f"{prefix}tests/{name}/main.rs")`.
   - Collect `explicit_paths = {p for paths in resolved.values() for p in paths}`.
   - When `autotests` is `True`, inspect candidate paths under `{prefix}tests/` from `tracked` and disk (`(root / directory / "tests")` direct `*.rs` files and `*/main.rs` files): infer `stem_name` from `tests/<stem_name>.rs` or `tests/<stem_name>/main.rs`, and add `resolved[stem_name] = (cand_path,)` **only** when `stem_name not in resolved` and `cand_path not in explicit_paths`.
4. Add `_owning_cargo_crate(caller_path: str, crates: Sequence[_CargoCrate]) -> _CargoCrate | None` returning the deepest `crate` whose `directory` is `""` or an ancestor prefix of `caller_path`.
5. Update `_cargo_test_stem_tokens(sub)` to preserve `__cargo_test__:<pkg>:<stem>` when `--exclude` is absent (and encode `__cargo_test__:<pkg>!<excl_csv>:<stem>` when `--exclude` is passed).
6. In `_extract_command_target_tokens(command)`: when `_cargo_test_invocation(sub)` is not `None`, skip raw option-value tokens before `--` for Cargo non-path flags (`--test`, `--bin`, `--example`, `--bench`, `--profile`, `-E`, `--filter-expr`, `--exclude`, `--features`, `-F`, `--jobs`, `-j`, `--target`, and `-p`/`--package`) so target matching goes cleanly through `_cargo_test_stem_tokens` without raw glob/dir leaks.
7. Rewrite `_cargo_test_token_covers(tok, caller_test, crates)`:
   - Parse `pkg_part, _, stem = tok.removeprefix(_CARGO_TEST_TOKEN).partition(":")`, splitting `pkg, _, excl_raw = pkg_part.partition("!")` and `excluded = set(filter(None, excl_raw.split(",")))`.
   - `selected = [c for c in crates if (fnmatch.fnmatchcase(c.name, pkg) if pkg else True) and not any(fnmatch.fnmatchcase(c.name, ex) for ex in excluded)]`.
   - `matched_paths = [p for c in selected for t_name, paths in c.targets.items() if fnmatch.fnmatchcase(t_name, stem) for p in paths]`.
   - Normalize `norm_caller = posixpath.normpath(caller_test.strip().replace("\\", "/")).removeprefix("./")`.
   - If `selected` or `_owning_cargo_crate(norm_caller, crates) is not None` (or for bare `"/" not in caller_test`, if `crates` is non-empty):
     - Return `any(Path(p).name == norm_caller for p in matched_paths)` when `"/" not in caller_test` else `norm_caller in matched_paths`.
   - Otherwise (manifestless fallback): match against `(f"**/tests/{stem}.rs", f"**/tests/{stem}/main.rs")`.

### 4. R6 `Integration results:` Target Operand Extractor (`skills/dev-implementation/resources/scripts/check_task_contract.py`)

1. Define `_RESULTS_NON_TARGET_VALUE_FLAGS: frozenset[str]` covering value-taking output, config, directory, coverage, and filter flags (`--junitxml`, `--junit-xml`, `--junit-prefix`, `--outputFile`, `--output-file`, `--output`, `--out`, `--output-dir`, `--test-results-dir`, `-o`, `--file-reporter`, `--xunit-output`, `--json-report-file`, `--html`, `--report-log`, `--result-log`, `--resultlog`, `--log-file`, `--debug-file`, `--lcov-path`, `--coverage-path`, `--coverageDirectory`, `--coverage-output`, `-c`, `--config`, `--config-file`, `--configuration`, `--ini`, `--override-ini`, `--rootdir`, `--basetemp`, `--confcutdir`, `--cache-dir`, `--chdir`, `-C`, `--dir`, `--directory`, `--project`, `--prefix`, `--target-dir`, `--manifest-path`, `--cov`, `--cov-report`, `--cov-config`, `--cov-fail-under`, `--cov-context`, `-k`, `-m`, `--markers`, `--ignore`, `--ignore-glob`, `--deselect`, `-W`, `--pythonwarnings`, `--import-mode`, `--tb`, `--maxfail`, `-n`, `--numprocesses`, `--dist`, `--timeout`, `--timeout-method`, `--durations`, `--durations-min`, `--seed`, `--reruns`, `--reruns-delay`, `--shard`, `--reporter`, `--format`, `--output-format`, `--color`, `--profile`, `-p`, `--package`, `--exclude`, `--bin`, `--example`, `--bench`, `-F`, `--features`, `--target`, `-E`, `--filter-expr`, `-j`, `--jobs`, `--test-threads`, `--flavor`, `--platform`, `--dart-define`, `--dart-define-from-file`) — strictly excluding boolean flags such as `--coverage`.
2. Implement `_command_target_operands(tokens: Sequence[str], roots: Sequence[str] = (), *, stop_at_arrow: bool = False) -> list[str]`:
   - Truncate at `"->"` when `stop_at_arrow` is `True`.
   - For each subcommand in `_split_subcommands(list(command))`:
     - Unwrap leading launchers via `unwrapped = sub_tokens[_unwrap_launcher_index(sub_tokens):]`.
     - If `_interpreter_family(unwrapped[0]) is not None`, run `scan = _scan_interpreter_prefix(unwrapped, 0)`:
       - If `scan.module_idx is not None`: `runner_args = unwrapped[scan.module_idx + 1 :]` (if module is `unittest` and `runner_args[:1] == ["discover"]`, preserve `-s` / `--start-directory` value as a target operand!).
       - Elif `scan.script_idx is not None`: `script_tok = unwrapped[scan.script_idx]`; if `_is_test_path(script_tok)` or `_matches_any_root(script_tok, roots)`, include `script_tok` in `operands`; `runner_args = unwrapped[scan.script_idx + 1 :]`.
       - Else: `runner_args = []`.
     - Else: strip leading runner subcommand (`cargo nextest run`, `<runner> test`, `vitest run`) to obtain `runner_args`.
     - Scan `runner_args` (respecting `--` option terminator): skip `flag=val` and boolean `-flag` tokens; for `tok in _RESULTS_NON_TARGET_VALUE_FLAGS`, advance `idx += 2` when `idx + 1 < len(runner_args)` and not `_looks_like_cli_flag(runner_args[idx + 1])`, else `idx += 1`; for remaining positional tokens, strip `::node_id` (`clean = tok.split("::", 1)[0].strip()`) and append when `"/" in clean` or `_matches_any_root(clean, roots)`.
   - Keep `_results_path_operands(tokens)` as a thin alias `return _command_target_operands(tokens, stop_at_arrow=True)` if referenced anywhere.
3. Update `check_hld_r6_coverage(check, stem, rows, hld_text)`:
   - Compute `result_operands = [_command_target_operands(_command_tokens(cmd), roots, stop_at_arrow=True) for cmd in tc.parse_integration_results(hld_text)]`.
   - If `not any(result_operands)`: `return`.
   - For each `TIER-C` `row`, extract `row_targets = dict.fromkeys(_command_target_operands(_command_tokens(row.command), roots, stop_at_arrow=False))`; for each `tok` matching `roots`, verify `any(_target_covers_path(r, tok) for ops in result_operands for r in ops)`.

### 5. Regression Tests (Plain Test Names & Docstrings — Zero Unregistered `[RPCPH-...]` Scenario IDs)

- **`tests/test_rpcph_parser_and_cli_flags_integration.py`**:
  1. Finding #2 tests: `dev_config.py --project-root --invented status --json` fails naming `--invented` (and `-r --invented`, `--pair one --invented`); negative number option values (`--limit -1 status --json`) and bare `"-"` values pass without swallowing flags or breaking subcommand entry.
  2. Finding #3 tests: `command_paths` drops inline code across `python3 -W ignore -c "print('a/b/c')"`, `python3 -X dev -c "print('a/b/c')"`, `python3 -Q new -c "print('a/b/c')"`, `bash -o pipefail -c "echo a/b/c"`, `bash +o errexit -e -c "echo a/b/c"`, `bash -euo pipefail -c "echo a/b/c"`, `node -r ./hooks/setup.mjs -e "console.log('a/b/c')"` (retaining `hooks/setup.mjs`), while preserving `configs/later.yaml` in `python3 -W ignore scripts/runner.py -c configs/later.yaml` and `bash -e scripts/missing.sh`; also test `check_kit_script_cli_flags` catching `--invented` in `python3 -W ignore $D3NEXUS_KIT/scripts/dev_config.py --invented`.
- **`tests/test_rpcph_design_gates_and_rust_grammar_integration.py`**:
  1. Finding #1 tests: extend Cargo `--test` parametrized matrix to cover unnamed `cargo test --test flow` (no `-p`) with `autotests = false` and/or `[[test]]` path override (`tests/flow.rs` rejected, `it/flow.rs` accepted), wildcard `--test 'fl*'` and wildcard `-p 'cart*'` when `autotests = true` and `[[test]]` overrides `flow -> it/flow.rs` (`tests/flow.rs` rejected, `it/flow.rs` and un-overridden `tests/flat.rs` accepted), and root-level `cart/Cargo.toml` with `-p cart --test flow` and `--test '*'` when `autotests = false`.
  2. Finding #4 tests: verify `Integration results:` with space-separated output/config/coverage flags (`python3 -m pytest --junitxml build/out.xml -> build/out.xml`, `python3 -m pytest -c configs/pytest.ini -o junit_family=xunit2 --basetemp build/tmp --rootdir . --cov src/pkg --cov-report xml:build/cov.xml -> build/out.xml`, `python3 -W ignore scripts/run_all.py -> build/out.xml`, `bash -o pipefail ./scripts/run_all.sh -> build/out.xml`) passes with `0 problems` when no explicit targets are named, while `python3 -m pytest --junitxml build/out.xml tests/unit/test_a.py -> build/out.xml` and `python3 -m pytest --cov tests/integration tests/unit/test_a.py -> build/out.xml` still fail on uncovered `tests/integration/test_b.py`.

## Scoped Tier 1 Verification Plan (For Role 2.3 `review-fixer`)

Run strictly scoped Tier 1 checks only (do NOT run repo-wide pytest or full `verify.sh` during the intermediate fix round):

1. `ruff check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py`
2. `ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py`
3. `mypy skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py --ignore-missing-imports --follow-imports=silent`
4. `python3 -m pytest -q --tb=short tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_phase2a_validator_parity.py tests/test_v142_task_contract_and_dispatch.py`
5. `python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py tests --scenarios .devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md --roots tests/`
