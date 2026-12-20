# Spec Delta

## Purpose

Defines editorial generation of Release Candidate pull request descriptions from new beta release notes combined with existing PR body context, while keeping GitHub Release notes and chat release announcements isolated.

## ADDED Requirements

### Requirement: Optional existing PR body input on release notification

The release notification endpoint (`POST /notify/release`) SHALL accept an optional base64-encoded existing PR body (`existing_pr_body_b64`) alongside `release_output_b64`. Omitting `existing_pr_body_b64` or passing an empty/whitespace-only value SHALL preserve existing behavior without error.

#### Scenario: Release notification without existing PR body
- **WHEN** a caller posts to `/notify/release` with only `release_output_b64` (such as GA `release.yml`)
- **THEN** the endpoint generates `summary` and notifies subscribed chats identically to current behavior
- **AND** `pr_summary` is empty or omitted without causing an error

#### Scenario: Release notification with existing PR body
- **WHEN** a caller posts to `/notify/release` with `release_output_b64` and a non-empty base64-encoded `existing_pr_body_b64`
- **THEN** the endpoint decodes `existing_pr_body_b64` as UTF-8 and generates a dedicated `pr_summary` in the response payload
- **AND** `summary` continues to be generated solely from `release_output_b64`

#### Scenario: Invalid base64 in existing PR body
- **WHEN** `existing_pr_body_b64` cannot be decoded as valid UTF-8 base64
- **THEN** the endpoint logs a warning and falls back cleanly without failing the release summary or chat notifications

### Requirement: Isolation of PR description generation from release notes and chat announcements

Generating `pr_summary` MUST NOT alter `summary` (used for GitHub Release notes) or the cached default-language announcement sent to subscribed Telegram/WhatsApp chats.

#### Scenario: Default-language chat receives release summary, not PR summary
- **WHEN** `/notify/release` processes a beta release with `existing_pr_body_b64` and at least one subscribed chat uses the default language
- **THEN** the GitHub Release `summary` and the default-language chat message are derived only from the release notes
- **AND** PR-specific notes or multi-beta PR history in `existing_pr_body_b64` do not leak into `summary` or chat notifications

#### Scenario: PR summary failure does not block release notifications
- **WHEN** the dedicated PR summary LLM call fails or returns empty content
- **THEN** `summary` and subscribed chat notifications still complete normally
- **AND** `pr_summary` is left empty so the workflow can fall back to `summary`

### Requirement: Editorial synthesis of existing PR body and new beta release notes

When generating `pr_summary`, the copywriting prompt SHALL instruct the model to synthesize the new beta release notes with the existing PR description using editorial judgment:
- Discard placeholder text (such as `Coming soon…`) and temporary WIP remarks (such as `"cleaning up, full description is coming later"`).
- Incorporate substantive author notes or reminders (such as migration or breaking-change callouts) into the description without echoing raw meta-instructions.
- Treat statistics (such as commit counts) as optional context that may be included if helpful or omitted.
- When the existing PR description already contains highlights from earlier beta versions on the same RC PR, preserve those highlights in explicit version subsections ordered newest-first under a single top title and overview reflecting the latest version.

#### Scenario: Placeholder PR body from create_pr
- **WHEN** `existing_pr_body_b64` contains `Coming soon…` and `__(20 commits since last release)__`
- **THEN** the PR copywriter receives both the new release notes and the existing PR body with instructions to discard the placeholder and treat the commit count as optional

#### Scenario: Multi-beta RC PR update
- **WHEN** `existing_pr_body_b64` contains a previous beta summary (e.g., `v3.2.0`) and `release_notes` contains new commits for `v3.2.1`
- **THEN** the PR copywriter is instructed to produce a unified top title/overview for `v3.2.1` with explicit version subsections ordered newest-first (`v3.2.1` above `v3.2.0`)

### Requirement: Beta CI workflow passes existing PR body and applies PR summary with fallback

The beta workflow (`.github/workflows/beta.yml`) SHALL fetch the current PR body before calling `/notify/release`, pass it as `existing_pr_body_b64`, and update the PR description using `pr_summary` when present, falling back to `summary` for backward compatibility.

#### Scenario: Beta workflow updates GitHub Release and PR independently
- **WHEN** `.github/workflows/beta.yml` receives a successful response from `/notify/release` containing both `summary` and `pr_summary`
- **THEN** `Update GitHub Release with summary` writes `summary` to the GitHub Release
- **AND** `Update PR with summary` writes `pr_summary` to the pull request body

#### Scenario: Backward-compatible fallback against older staging deployment
- **WHEN** `/notify/release` returns only `summary` (without `pr_summary`)
- **THEN** `Update PR with summary` falls back to `summary` and updates the pull request body without failing
