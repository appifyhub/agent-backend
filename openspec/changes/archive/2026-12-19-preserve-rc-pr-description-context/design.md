# Design

## Context

See `proposal.md` for motivation. Today:
- `.github/workflows/beta.yml` calls `tools/publish_github_release.py` (`BUILD_QUALITY=BETA`), which diffs `latest_beta_tag..HEAD`, creates a GitHub Pre-Release, and outputs `release_output_b64`.
- `beta.yml` waits for staging to boot the new version, then posts `{"release_output_b64": "..."}` to staging `POST /notify/release` (`src/main.py:195`), handled by `respond_with_summary()` (`src/features/announcements/release_summary_responder.py:59`).
- `respond_with_summary()` runs `di.release_summary_service(release_notes, None, tool).execute()`, caches that result in `translations_cache` under the default language (`translations.save(stripped_content)`), and returns it as `result.summary`. Subscribed Telegram/WhatsApp chats in the default language reuse that cached string.
- `beta.yml` then writes `result.summary` to **both** `gh release edit` and `gh pr edit --body-file summary.txt`.

## Goals / Non-Goals

**Goals:**
- Allow `beta.yml` to pass the current PR body to `/notify/release` and receive an editorially synthesized `pr_summary`.
- Keep `result.summary`, GitHub Release notes, and `translations_cache` (subscribed chat announcements) completely isolated from PR body content.
- Keep `tools/create_pr`, `tools/publish_github_release.py`, `qa.yml`, and `release.yml` untouched.
- Maintain full backward compatibility across staging rollout skew (new workflow talking to older staging image, or older workflow talking to newer staging image).

**Non-Goals:**
- Harvesting GitHub PR discussion comments (`gh pr comment`).
- Carrying RC PR notes forward into GA `release.yml` (push to `release`).
- Changing the `tools/create_pr` placeholder format or adding HTML comment markers.

## Decisions

### 1. Optional `existing_pr_body_b64` field on `ReleaseOutputPayload`
Add `existing_pr_body_b64: str | None = None` directly on `ReleaseOutputPayload` (`src/api/model/release_output_payload.py`) rather than embedding it inside `release_output_b64`.
- **Rationale:** `release_output_b64` is produced by `tools/publish_github_release.py`, which is shared by `qa.yml`, `beta.yml`, and `release.yml` and has no PR awareness. Keeping `existing_pr_body_b64` as a sibling field on `ReleaseOutputPayload` leaves `publish_github_release.py` untouched. Base64 encoding avoids JSON/shell escaping issues for arbitrary Markdown in `beta.yml`.
- **Compatibility:** Pydantic v2 ignores unknown fields by default, so an older staging image will ignore `existing_pr_body_b64` if staging rollout times out.

### 2. Separate `pr_summary` pass in `respond_with_summary()`
Add `pr_summary: str = ""` to `SummaryResult` (`to_dict()` includes `"pr_summary": self.pr_summary`). When `existing_pr_body_b64` decodes to non-empty text, `respond_with_summary()` runs a second `di.release_summary_service(release_notes, None, tool, existing_pr_body).execute()` call, strips title formatting with `_strip_title_formatting`, and stores it in `result.pr_summary` without touching `translations_cache`.
- **Rationale:** Because `translations.save(stripped_content)` caches `result.summary` for default-language chats, reusing `result.summary` would leak PR notes and multi-beta PR history into Telegram/WhatsApp chats and GitHub Pre-Release notes. A separate pass costs one extra LLM call per beta build and guarantees clean isolation.
- **Resilience:** Wrap decoding and the `pr_summary` LLM call in its own `try/except`: if decoding or generation fails, log a warning and leave `result.pr_summary = ""` so `result.summary` and chat notifications still succeed, and `beta.yml` falls back to `summary`.

### 3. Optional `existing_pr_body` parameter on `ReleaseSummaryService` and `DI.release_summary_service`
Extend `ReleaseSummaryService.__init__` and `DI.release_summary_service` with an ordinary optional parameter `existing_pr_body: str | None = None` (no `*` keyword-only separators per project rules).
- When `existing_pr_body` is provided (and `target_chat is None`):
  - Resolve the prompt via `prompt_resolvers.copywriting_new_release_version(chat_type, target_chat, include_existing_pr_body = True)` (adding a dedicated format/instruction fragment in `prompt_library.py`).
  - Structure the `HumanMessage` with clear delimiters separating `# New release changes` (`raw_notes`) and `# Existing PR description` (`existing_pr_body`) so the model reliably distinguishes new commits from prior PR text.
- When `existing_pr_body` is `None` or blank: prompt and `HumanMessage` are identical to today.

### 4. Editorial prompt rules (`prompt_library.py`)
Add a concise fragment (e.g., `prompt_library.formats.copywriting_pr_description_update`) appended only when updating a PR description:
- Discard placeholder text (e.g., `Coming soon…`) and temporary WIP notes (e.g., `"cleaning up, full description is coming later"`).
- Follow substantive author notes/reminders (e.g., migration or breaking-change callouts) by weaving the point into the description without echoing raw meta-instructions.
- Treat statistics (e.g., commit counts) as optional context.
- When the existing PR description already summarizes earlier beta versions of this release candidate, keep those highlights in explicit version subsections ordered newest-first (e.g., `### v3.2.1` above `### v3.2.0`) under a single top title and overview reflecting the latest version.

### 5. `beta.yml` fetch, payload, and fallback
- Before `Notify of release` (or inside it), fetch the current PR body with `gh pr view "$PR_NUMBER" --json body --jq '.body // ""'` (tolerating failure with `|| true`) and base64-encode it (`base64 -w 0`).
- Build the JSON request body safely with `jq -n` (or conditional JSON key when non-empty) and pass via `--data-binary @-` to avoid command-line length or quoting issues on large PR bodies.
- Extract `PR_SUMMARY=$(echo "$SUMMARY_RESPONSE" | jq -r 'if (.pr_summary // "") != "" then .pr_summary else (.summary // "") end')` and emit `pr_summary_b64` as a step output.
- `Update GitHub Release with summary` continues using `summary_b64`; `Update PR with summary` uses `pr_summary_b64`.

## Risks / Trade-offs

- **Multi-beta drift over many pushes:** Re-summarizing previous LLM output across 4–5 beta pushes on the same RC PR can gradually compress older details. Mitigated by instructing explicit version subsections newest-first so older version bullets are preserved rather than repeatedly rewritten into prose.
- **Extra LLM call latency/cost on beta builds:** One additional copywriting call per beta push (only on `beta.yml`, never on `qa.yml` or `release.yml`). Negligible relative to Docker build and staging rollout.
- **Unverified staging rollout timing:** If staging times out and stays on an older image, `beta.yml` falls back to `summary` automatically via `jq` fallback.
