Sử dụng `/dev-brainstorming` -> `/writing-plans` kết hợp `/writing-skills` và `@quality_check` trong repo `/Users/danhdueexoictif/AllProjects/ai-agent-tools` để xử lý dứt điểm 4 quan sát cải tiến (`0001`–`0004`) phát sinh thực tế khi nâng cấp `/quality_check` v2 cho `D3Nexus`.

### Nguồn hồ sơ quan sát (đọc đầy đủ trước khi thiết kế)
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0001-sync-repo-local-manifest-validators-on-additive-schema.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0002-relativize-outside-wrapper-dir-paths-in-resolve-quality.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0003-use-argparse-remainder-for-playwright-harness-test-cmd.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0004-scope-ui-review-on-empty-diff-against-valid-base-ref.md`

### Phạm vi kỹ thuật cần triển khai trong `ai-agent-tools`

1. **[0001] Đồng bộ validator manifest nội bộ của repo khi nâng cấp schema additive (`setup_quality_check` & `rust-quality-check`)**:
   - Cập nhật `skills/setup_quality_check/SKILL.md` và `skills/rust-quality-check/SKILL.md`: bổ sung bước pre-flight yêu cầu agent khi thêm các khóa additive v1/v2 (như `test_routing`, `coverage.package_floors`, `standards_catalog`) vào `.agents/quality/*-quality.json` phải grep các công cụ build/task nội bộ của repo (`xtask`, `buildSrc`, `scripts/quality`) để tìm và đồng bộ song hành các whitelist khóa JSON cứng (ví dụ `ALLOWED_RUST_MANIFEST_KEYS`, `ALLOWED_COVERAGE_KEYS`).

2. **[0002] Chuẩn hóa đại số đường dẫn POSIX quanh `--directory` wrapper (`dev-implementation`)**:
   - Trong `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py` (`_rewrite_for_wrapper_dir`): khi lệnh dùng wrapper đổi thư mục (như `uv --directory apps/align-worker`, `--prefix`, `-C`) và file mục tiêu nằm ngoài `wrapper_dir` (ví dụ `scripts/quality/foo.py`), tính `posixpath.relpath(path, wrapper_dir)` (`../../scripts/quality/foo.py`) thay vì giữ nguyên đường dẫn gốc của repo gây lỗi `ENOENT`.
   - Trong `skills/dev-implementation/resources/scripts/check_task_contract.py` (`_resolve_target_with_wrapper_dir`): bọc kết quả ghép `f"{wrapper_dir}/{clean}"` bằng `posixpath.normpath(...)` để `apps/align-worker/../../scripts/quality/foo.py` chuẩn hóa về `scripts/quality/foo.py` và khớp `_target_covers_path`.
   - Viết unit test TDD (RED -> GREEN) bao phủ cả hai chiều `resolve_task_quality_plan.py` và `check_task_contract.py`.

3. **[0003] Hỗ trợ cờ con có dấu gạch ngang (`--no-install`) trong `--test-cmd` (`web-quality-check` & `setup_quality_check`)**:
   - Trong `skills/web-quality-check/resources/scripts/run_playwright_harness.py`: đổi định nghĩa `--test-cmd` từ `nargs="+"` sang `nargs=argparse.REMAINDER` (tự động lược bỏ token `"--"` đứng đầu nếu có, báo lỗi rõ ràng nếu danh sách lệnh rỗng, và giữ tương thích ngược với các cách gọi hiện hữu); đồng thời bọc `subprocess.run` trong `run_playwright_suite` bắt `OSError` (`FileNotFoundError`, `NotADirectoryError`) trả về trạng thái `BLOCKED` thay vì văng traceback chưa bắt.
   - Đảm bảo thứ tự tham số trong tài liệu/mẫu của `skills/web-quality-check/SKILL.md` và `skills/setup_quality_check/SKILL.md` đặt `--cwd` / `--healthcheck-*` trước `--test-cmd npx --no-install playwright test`.
   - Viết unit test TDD kiểm chứng `--cwd apps/learning-web --test-cmd npx --no-install playwright test` và nhánh `OSError -> BLOCKED`.

4. **[0004] Xử lý đúng trường hợp diff rỗng khi `HEAD == base_ref` trong `audit_ui_state_and_styles.py` (`web-quality-check`)**:
   - Trong `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`: bổ sung cờ tường minh `--all-files` cho mục đích quét toàn bộ repo ở profile `scheduled`; khi không bật `--all-files` và `base_ref_exists` là `True` mà `len(ui_modified) == 0` (kể cả khi `len(modified_files) == 0`, tức đang đứng trực tiếp trên `HEAD == base_ref` với working tree sạch), trả về `status = "NOT_APPLICABLE"` (`scope_unmodified`, exit `0`) thay vì rơi vào nhánh quét toàn repo không có `_filter_preexisting_base_findings`.
   - Viết unit test TDD cho cả 3 kịch bản: (a) `HEAD == base_ref` không có `--all-files` -> `NOT_APPLICABLE`, (b) `HEAD == base_ref` có `--all-files` -> quét toàn bộ repo, (c) có file UI thay đổi so với `base_ref` -> chạy `scoped_mode` kèm `_filter_preexisting_base_findings`.

### Ràng buộc & Kiểm chứng bắt buộc
1. Tuân thủ `CRITICAL_RULES.md`: chạy `python3 scripts/resume_context.py` đầu tiên, dừng xin phê duyệt thiết kế trước khi sửa code, và **TUYỆT ĐỐI KHÔNG chạy `git push`** khi chưa có xác nhận.
2. Chạy đầy đủ bộ test của `pytest` cho các script vừa sửa, `./scripts/verify.sh`, và `@quality_check` / `@doc_quality_check` đạt `PASS` (`0 findings`).
3. Sau khi hoàn tất và kiểm chứng xanh, cập nhật trạng thái `resolved` và chuyển 4 file quan sát `0001`–`0004` vào `archive/` theo đúng quy ước `references/observation-log.md` của `task-observer`.Sử dụng `/dev-brainstorming` -> `/writing-plans` kết hợp `/writing-skills` và `@quality_check` trong repo `/Users/danhdueexoictif/AllProjects/ai-agent-tools` để xử lý dứt điểm 4 quan sát cải tiến (`0001`–`0004`) phát sinh thực tế khi nâng cấp `/quality_check` v2 cho `D3Nexus`.

### Nguồn hồ sơ quan sát (đọc đầy đủ trước khi thiết kế)
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0001-sync-repo-local-manifest-validators-on-additive-schema.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0002-relativize-outside-wrapper-dir-paths-in-resolve-quality.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0003-use-argparse-remainder-for-playwright-harness-test-cmd.md`
- `/Users/danhdueexoictif/AllProjects/D3Nexus/skill-observations/observation-log/0004-scope-ui-review-on-empty-diff-against-valid-base-ref.md`

### Phạm vi kỹ thuật cần triển khai trong `ai-agent-tools`

1. **[0001] Đồng bộ validator manifest nội bộ của repo khi nâng cấp schema additive (`setup_quality_check` & `rust-quality-check`)**:
   - Cập nhật `skills/setup_quality_check/SKILL.md` và `skills/rust-quality-check/SKILL.md`: bổ sung bước pre-flight yêu cầu agent khi thêm các khóa additive v1/v2 (như `test_routing`, `coverage.package_floors`, `standards_catalog`) vào `.agents/quality/*-quality.json` phải grep các công cụ build/task nội bộ của repo (`xtask`, `buildSrc`, `scripts/quality`) để tìm và đồng bộ song hành các whitelist khóa JSON cứng (ví dụ `ALLOWED_RUST_MANIFEST_KEYS`, `ALLOWED_COVERAGE_KEYS`).

2. **[0002] Chuẩn hóa đại số đường dẫn POSIX quanh `--directory` wrapper (`dev-implementation`)**:
   - Trong `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py` (`_rewrite_for_wrapper_dir`): khi lệnh dùng wrapper đổi thư mục (như `uv --directory apps/align-worker`, `--prefix`, `-C`) và file mục tiêu nằm ngoài `wrapper_dir` (ví dụ `scripts/quality/foo.py`), tính `posixpath.relpath(path, wrapper_dir)` (`../../scripts/quality/foo.py`) thay vì giữ nguyên đường dẫn gốc của repo gây lỗi `ENOENT`.
   - Trong `skills/dev-implementation/resources/scripts/check_task_contract.py` (`_resolve_target_with_wrapper_dir`): bọc kết quả ghép `f"{wrapper_dir}/{clean}"` bằng `posixpath.normpath(...)` để `apps/align-worker/../../scripts/quality/foo.py` chuẩn hóa về `scripts/quality/foo.py` và khớp `_target_covers_path`.
   - Viết unit test TDD (RED -> GREEN) bao phủ cả hai chiều `resolve_task_quality_plan.py` và `check_task_contract.py`.

3. **[0003] Hỗ trợ cờ con có dấu gạch ngang (`--no-install`) trong `--test-cmd` (`web-quality-check` & `setup_quality_check`)**:
   - Trong `skills/web-quality-check/resources/scripts/run_playwright_harness.py`: đổi định nghĩa `--test-cmd` từ `nargs="+"` sang `nargs=argparse.REMAINDER` (tự động lược bỏ token `"--"` đứng đầu nếu có, báo lỗi rõ ràng nếu danh sách lệnh rỗng, và giữ tương thích ngược với các cách gọi hiện hữu); đồng thời bọc `subprocess.run` trong `run_playwright_suite` bắt `OSError` (`FileNotFoundError`, `NotADirectoryError`) trả về trạng thái `BLOCKED` thay vì văng traceback chưa bắt.
   - Đảm bảo thứ tự tham số trong tài liệu/mẫu của `skills/web-quality-check/SKILL.md` và `skills/setup_quality_check/SKILL.md` đặt `--cwd` / `--healthcheck-*` trước `--test-cmd npx --no-install playwright test`.
   - Viết unit test TDD kiểm chứng `--cwd apps/learning-web --test-cmd npx --no-install playwright test` và nhánh `OSError -> BLOCKED`.

4. **[0004] Xử lý đúng trường hợp diff rỗng khi `HEAD == base_ref` trong `audit_ui_state_and_styles.py` (`web-quality-check`)**:
   - Trong `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`: bổ sung cờ tường minh `--all-files` cho mục đích quét toàn bộ repo ở profile `scheduled`; khi không bật `--all-files` và `base_ref_exists` là `True` mà `len(ui_modified) == 0` (kể cả khi `len(modified_files) == 0`, tức đang đứng trực tiếp trên `HEAD == base_ref` với working tree sạch), trả về `status = "NOT_APPLICABLE"` (`scope_unmodified`, exit `0`) thay vì rơi vào nhánh quét toàn repo không có `_filter_preexisting_base_findings`.
   - Viết unit test TDD cho cả 3 kịch bản: (a) `HEAD == base_ref` không có `--all-files` -> `NOT_APPLICABLE`, (b) `HEAD == base_ref` có `--all-files` -> quét toàn bộ repo, (c) có file UI thay đổi so với `base_ref` -> chạy `scoped_mode` kèm `_filter_preexisting_base_findings`.

### Ràng buộc & Kiểm chứng bắt buộc
1. Tuân thủ `CRITICAL_RULES.md`: chạy `python3 scripts/resume_context.py` đầu tiên, dừng xin phê duyệt thiết kế trước khi sửa code, và **TUYỆT ĐỐI KHÔNG chạy `git push`** khi chưa có xác nhận.
2. Chạy đầy đủ bộ test của `pytest` cho các script vừa sửa, `./scripts/verify.sh`, và `@quality_check` / `@doc_quality_check` đạt `PASS` (`0 findings`).
3. Sau khi hoàn tất và kiểm chứng xanh, cập nhật trạng thái `resolved` và chuyển 4 file quan sát `0001`–`0004` vào `archive/` theo đúng quy ước `references/observation-log.md` của `task-observer`.