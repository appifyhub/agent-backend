# Proposal

## Why

The beta CI workflow (`.github/workflows/beta.yml`) currently overwrites the entire Release Candidate PR description with `gh pr edit --body-file summary.txt` on every beta build. This discards valuable maintainer notes (such as migration reminders or context hints) and wipes out earlier beta version summaries on multi-beta RC PRs, while only needing to discard placeholder text (such as `tools/create_pr`'s `Coming soon…` stub) and temporary WIP remarks.

## What Changes

- Extend the `/notify/release` request payload (`ReleaseOutputPayload`) with an optional `existing_pr_body_b64` field so callers can supply the current PR description without breaking existing callers (`release.yml` or older workflows).
- Extend `respond_with_summary()` (`src/features/announcements/release_summary_responder.py`) to run a dedicated PR-description copywriting pass when `existing_pr_body_b64` is provided, returning `pr_summary` in `SummaryResult` while leaving `summary` (GitHub Release notes) and `translations_cache` (subscribed Telegram/WhatsApp chats) untouched.
- Extend `ReleaseSummaryService` (`src/features/announcements/release_summary_service.py`) and `DI.release_summary_service()` (`src/di/di.py`) to accept optional `existing_pr_body` context and format the LLM input with clearly delimited sections for the new release changes and the existing PR description.
- Add a dedicated PR-description prompt fragment in `src/features/prompting/prompt_library.py` (wired via `src/features/integrations/prompt_resolvers.py`) instructing the copywriter to:
  - discard placeholder text (e.g., `Coming soon…`) and temporary WIP notes,
  - incorporate substantive author notes/reminders without echoing raw meta-instructions,
  - treat stats (e.g., commit counts) as optional context, and
  - preserve earlier beta version highlights in explicit version subsections ordered newest-first under a single top title/overview.
- Update `.github/workflows/beta.yml` to fetch the current PR body (`gh pr view`), base64-encode it as `existing_pr_body_b64` when calling `/notify/release`, and update the PR body with `jq -r '.pr_summary // .summary // ""'` (falling back gracefully if staging has not yet rolled out the new endpoint behavior).
- Add focused unit tests in `test/features/announcements/test_release_summary_responder.py` covering optional `existing_pr_body_b64` handling, `pr_summary` generation, and isolation from `summary` and chat translations.

## Capabilities

### New Capabilities
- `rc-pr-description-generation`: Editorial generation of Release Candidate PR descriptions that synthesizes new beta release notes with existing PR body context (preserving author hints and multi-beta version history while discarding placeholders and WIP remarks), isolated from GitHub Release notes and chat announcements.

### Modified Capabilities
- None.

## Impact

- **Backend API & announcements:** `src/api/model/release_output_payload.py`, `src/features/announcements/release_summary_responder.py`, `src/features/announcements/release_summary_service.py`, `src/di/di.py`.
- **Prompting & integrations:** `src/features/prompting/prompt_library.py`, `src/features/integrations/prompt_resolvers.py`.
- **CI/CD workflow:** `.github/workflows/beta.yml`.
- **Tests:** `test/features/announcements/test_release_summary_responder.py`.
- **Unchanged:** `tools/create_pr`, `tools/publish_github_release.py`, `.github/workflows/qa.yml`, `.github/workflows/release.yml`, GitHub Release note generation, and Telegram/WhatsApp chat announcement delivery.
