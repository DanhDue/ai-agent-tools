# Cross-Model Review: account_exposure_hardening

## Round 1

- **Date**: 2026-12-24T08:25:45Z
- **SHA**: 9e57dc32e1f8b06f96d2769b23d6448f26708f2e
- **Base**: main
- **CLI**: agy
- **Profile**: pool
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google
- **Skipped**: 16 agy pool profiles (13 disabled, 3 quota)
- **Position**: concerns
- **Strongest-Objection**: Explicit real_home arguments in model_discovery and tasks_server are not forwarded to their quota_dashboard.html cache readers when D3NEXUS_QUOTA_STATE_DIR is unset, and _replace_pass_file does not unlink its temp file on KeyboardInterrupt.
- **Raw log**: `build/reviews/account_exposure_hardening_code_round1_9e57dc3.raw.log`
- **Post-Sweep-SHA**: 8d9f49bac1ac2950e6790bab2b78b9cbd54c97ff

### Red-Team Top-3 Risks

1. Old profile keychain password remains in public git history until Role 1.0 runs d3nexus keychain-rotate --apply on every host machine.
2. Callers passing an explicit real_home to model_discovery or tasks_server outside pytest (without D3NEXUS_QUOTA_STATE_DIR or REAL_HOME set) read the ambient host quota_dashboard.html cache instead of the target home's cache.
3. Rule E2 enforces only the four fixed password spellings (LCD-3) and rule E3 remains warn-only (571 tracked files name host profile directories) until the follow-up backlog epic lands.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | scripts/model_discovery.py:137-152 | `_quota_dashboard_html_path()` and `read_cached_quota_profiles()` call `_pc.get_real_home(None)` without accepting `real_home`, so `choose_default_agy_profile(real_home)` (`L225`) and `discover_available_models(..., real_home=real_home)` (`L674`) ignore an explicit `real_home` when `D3NEXUS_QUOTA_STATE_DIR` is unset. Proposed: Add optional `real_home: Path \| str \| None = None` to `_quota_dashboard_html_path` and `read_cached_quota_profiles`, pass it to `_pc.get_real_home(real_home)`, and forward `real_home` from `L225` and `L674`. | fixed in 8d9f49b |
| 2 | Minor | skills/check-tasks/resources/scripts/tasks_server.py:250-268 | `_find_quota_dashboard_html` and `_load_cached_quota_profiles_map` resolve `Path(get_real_home())` without an optional `real_home` parameter, ignoring explicit `real_home` / `self.agy_pool_real_home` in `discover_agy_pool_candidates` (`L309`), `add_agy_pool_profile` (`L369`), and `_models_state_fingerprint` (`L3301`) when `D3NEXUS_QUOTA_STATE_DIR` is unset. Proposed: Add keyword-only `real_home: Path \| str \| None = None` to `_find_quota_dashboard_html` and `_load_cached_quota_profiles_map` and forward `r_home` / `real_home` from `L309`, `L369`, and `L3301`. | fixed in 8d9f49b |
| 3 | Minor | scripts/keychain_rotate.py:88-96 | `_replace_pass_file` catches only `OSError` when unlinking the `0o600` temporary file `tmp`, leaving `keychain_pass.tmp<pid>` on disk if `KeyboardInterrupt` arrives during `write`, `fsync`, or `os.replace` (unlike `agy_quota._write_private_file`). Proposed: Change `except OSError:` at `L94` to `except BaseException:` and wrap `tmp.unlink(missing_ok=True)` in `contextlib.suppress(OSError)` before `raise`. | fixed in c377306b |

Raw output:

```text
Position: concerns
Strongest-Objection: Explicit real_home arguments in model_discovery and tasks_server are not forwarded to their quota_dashboard.html cache readers when D3NEXUS_QUOTA_STATE_DIR is unset, and _replace_pass_file does not unlink its temp file on KeyboardInterrupt.
Verdict: PASS
```
