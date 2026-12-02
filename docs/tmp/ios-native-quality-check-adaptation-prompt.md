Triển khai và tích hợp gói cập nhật skill đã được stage từ phiên review `task-observer` của `ios_digital_wallet` (observations `#2036`, `#2037`, `#2038` trong `skill-observations/observation-log/`) vào repo `ai-agent-tools` và đồng bộ sang plugin `d3nexus` local.

### Nguồn bản stage đã kiểm định
- Thư mục stage: `/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet/skill-observations/skill-updates/2026-11-28/`
- Manifest chi tiết: `/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet/skill-observations/skill-updates/PENDING.md`
- Script cài đặt: `/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet/skill-observations/skill-updates/2026-11-28/apply_staged_updates.sh`

### Nội dung 3 cải tiến cần áp dụng (4 skills: `dev-implementation`, `dev-designer`, `ios-quality-check`, `quality_check`)
1. **`#2037` — SwiftPM `--parallel` + `--xunit-output` (`dev-implementation`, `dev-designer`, `ios-quality-check`)**:
   - Trong `skills/dev-implementation/resources/scripts/check_task_contract.py` (`check_tier_c_report_flags`, `check_task`, `check_hld`) + `test_check_task_contract.py`: chặn tĩnh lệnh `swift test ... --xunit-output` thiếu cờ `--parallel` (do Swift 6 chạy tuần tự sẽ âm thầm bỏ qua việc ghi file XCTest JUnit XML).
   - Cập nhật ví dụ và quy tắc trong `skills/dev-designer/SKILL.md`, `skills/dev-designer/references/verification-rows.md`, và `skills/ios-quality-check/SKILL.md` (đồng thời chuẩn hóa `./scripts/module_boundary_whitelist.txt` để pass `validate-skill-bundle.py`).
2. **`#2038` — Chặn gộp nhiều report file vào 1 dòng `TIER-C` đơn `results` (`dev-implementation`, `dev-designer`)**:
   - Trong `skills/dev-implementation/resources/scripts/check_task_contract.py` (`check_tier_c_report_flags`) + `test_check_task_contract.py`: chặn dòng `TIER-C` phát ra `>= 2` file report (`--xunit-output`, `--junitxml`, `--junit-xml`, `--outputFile`, `--output-file`, `--test-reporter-destination`, `--file-reporter`) trong khi cột `Expect` chỉ đăng ký 1 đường dẫn file `.xml`/`.json` (vẫn cho phép `results <directory>` cho Gradle/Swift Testing).
   - Tài liệu hóa quy tắc tách 1 dòng `TIER-C` cho mỗi file XML report trong `skills/dev-designer/SKILL.md` và `skills/dev-designer/references/verification-rows.md`.
3. **`#2036` — Đồng bộ metadata `coverage_floors.json` & cờ `--registry` (`quality_check`, `dev-implementation`)**:
   - Đồng bộ tập khóa metadata top-level `{"schema_version", "version", "description", "notes", "default_core_floor"}` giữa `_FLOOR_METADATA_KEYS` trong `skills/quality_check/resources/scripts/check_diff_coverage.py` và `_RESERVED_FLOOR_KEYS` trong `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py`.
   - Trong `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`main`), `skills/quality_check/SKILL.md`, và `test_quality_provider_acceptance.py`: hỗ trợ cờ tùy chọn `--registry <path>` song song với đối số vị trí `registry_file` (fail-closed nếu thiếu cả hai hoặc truyền 2 đường dẫn xung đột).

### Quy trình thực thi & Kiểm chứng bắt buộc
1. Chạy `python3 scripts/resume_context.py` đầu tiên theo `CRITICAL_RULES.md`.
2. Xem trước và đối chiếu diff với bản live hiện tại của `ai-agent-tools` (đảm bảo không ghi đè thay đổi mới hơn nếu có):
   `bash /Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet/skill-observations/skill-updates/2026-11-28/apply_staged_updates.sh --dry-run`
3. Áp dụng vào `ai-agent-tools` (và đồng bộ sang `~/.gemini/config/plugins/d3nexus/skills` trên các profile nếu repo có script đồng bộ plugin chuẩn, hoặc dùng `--sync-plugin`), sau đó chạy kiểm tra chất lượng:
   - `ruff format --check` & `ruff check` & `mypy` trên các file Python đã sửa (`check_task_contract.py`, `test_check_task_contract.py`, `resolve_task_quality_plan.py`, `check_diff_coverage.py`, `verify_polyglot_registry.py`, `test_quality_provider_acceptance.py`)
   - `PYTHONPATH=. python3 -m pytest skills/quality_check/resources/scripts/test_quality_provider_acceptance.py skills/quality_check/resources/scripts/test_validate_quality_contract.py skills/dev-implementation/resources/scripts/test_check_task_contract.py -q --tb=short`
   - `bash scripts/verify.sh` và `@quality_check` (`verify_polyglot_registry.py --registry .agents/quality/check_quality.json --profile epic --execute --compact`)
4. Kiểm tra trạng thái `#2036`, `#2037`, `#2038` trong `skill-observations/observation-log/` đã là `status: actioned` (`resolved: "2026-11-28"`), cập nhật `skill-observations/last-review-date.txt` nếu cần, và xóa entry tương ứng trong `/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet/skill-observations/skill-updates/PENDING.md` sau khi đã cài đặt xong.
5. Commit trên nhánh làm việc của `ai-agent-tools` theo đúng chuẩn `[TASK_OBSERVER] Apply iOS quality and SwiftPM Tier C contract observations` (không kèm trailer `Co-Authored-By:` và TUYỆT ĐỐI KHÔNG chạy `git push` khi chưa có xác nhận).