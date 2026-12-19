# Tasks

## 1. Backend Payload, Prompting, and Release Summary Service

- [x] 1.1 Add optional `existing_pr_body_b64: str | None = None` to `ReleaseOutputPayload` in `src/api/model/release_output_payload.py`.
- [x] 1.2 Add the PR-description editorial prompt fragment in `src/features/prompting/prompt_library.py` and wire `include_existing_pr_body: bool = False` in `prompt_resolvers.copywriting_new_release_version` (`src/features/integrations/prompt_resolvers.py`).
- [x] 1.3 Extend `ReleaseSummaryService.__init__` (`src/features/announcements/release_summary_service.py`) and `DI.release_summary_service` (`src/di/di.py`) with optional `existing_pr_body: str | None = None` to format the delimited `HumanMessage` and select the PR-update prompt when provided.
- [x] 1.4 Update `SummaryResult` and `respond_with_summary()` (`src/features/announcements/release_summary_responder.py`) to decode optional `existing_pr_body_b64`, run the isolated `pr_summary` LLM call without touching `summary` or `translations_cache`, and degrade gracefully on decode/LLM failure.

## 2. Beta CI Workflow

- [x] 2.1 Update `.github/workflows/beta.yml` to fetch the existing PR body via `gh pr view`, base64-encode it as `existing_pr_body_b64` in the `/notify/release` request payload, emit `pr_summary_b64` (falling back to `summary`), and use `pr_summary_b64` in `Update PR with summary` while keeping `Update GitHub Release with summary` on `summary_b64`.

## 3. Tests and Verification

- [x] 3.1 Add focused unit tests in `test/features/announcements/test_release_summary_responder.py` covering `existing_pr_body_b64` decoding, `pr_summary` generation, isolation from `summary` and default-language chat notifications, and graceful fallback on invalid base64 or PR-summary failure.
- [x] 3.2 Run Ruff, `tools/check_spacing.py`, and the offline pytest suite to verify all checks pass.
