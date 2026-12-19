# Design

## Context

See `proposal.md` for motivation and GitHub issue #454 context.

Current pipeline:
1. `TwitterStatusFetcher.__parse_structured()` (`src/features/web_browsing/twitter_status_fetcher.py`) fetches `note_tweet` and `entities` from X API v2 and calls `__process_urls()`.
2. Empirically verified on X API v2 responses for issue #454: `note_tweet.entities.urls` contains `{start, end, url, expanded_url, display_url}` and omits `title`/`description`/`images`/`unwound_url`, whereas `data.entities.urls` covers only the truncated 280-character preview (with different `t.co` hashes).
3. `__process_urls()` currently strips every non-Twitter `t.co` URL before checking `if title or description:`, erasing links with no preview metadata; uses a raw substring check (`"x.com/" in expanded`) that falsely matches unrelated domains ending in `x.com`; and truncates domains with `parts[-2:]` (collapsing `*.api.bund.dev` to `bund.dev`).
4. `SocialCardOrchestrator` already shortens `post.source_url` and each `link_preview.expanded_url` through `di.url_shortener(..., valid_until = now + 365d)`, though `link_preview.py` currently ignores `SocialLinkPreviewAsset.short_url`.
5. `embedded_post.py` runs `_URL_RE.sub("", post.text)` and erases all `https?://\S+` tokens inside quoted/replied cards.

## Goals / Non-Goals

**Goals:**
- Keep `TwitterStatusFetcher` responsible for X-specific entity resolution (stripping self-media and the rendered quoted-tweet URL, expanding all other `t.co` links).
- Keep Policy 1, `[N]` marker assignment, preview capping (max 2), shortening, and reference-list rendering inside platform-agnostic `features/social_cards/` modules so any future `SocialPostProvider` inherits the behavior automatically.
- Ensure long URLs and shortener outages never overflow card bounds or stall rendering.
- Keep embedded (quoted/replied) posts readable and free of footnote collisions or extra shortener calls.

**Non-Goals:**
- Merging `data.entities.urls` metadata back onto `note_tweet.entities.urls` (multi-link note tweets do not benefit from attaching partial preview cards from the first 280 characters).
- Thread expansion / multi-tweet stitching for multi-part X threads.
- Multi-column footnote layouts (user explicitly requires one link per line, always newline-separated).
- Superscript SVG positioning (user explicitly requires baseline contrast-colored `[1]`, `[2]` markers).

## Decisions

### 1. Clean separation between X entity expansion and social-card link formatting

- **`TwitterStatusFetcher`** (`src/features/web_browsing/twitter_status_fetcher.py`):
  - Add hostname-based `_is_twitter_host(url)` using `urlparse(url).hostname` (`x.com`, `twitter.com`, or subdomains).
  - Add `_extract_domain(url)` using `urlparse(url).hostname` with only leading `www.` stripped (preserving subdomains like `tagesschau.api.bund.dev`).
  - In `__process_urls(text, entity_urls, quoted_tweet_id)`:
    - Strip self-media URLs (`_is_twitter_host(expanded)` and `f"/status/{self.__tweet_id}/" in expanded`).
    - For other Twitter/X URLs with `/status/{id}`: if `quoted_tweet_id` is unset, adopt it; strip the URL only if its tweet ID matches `quoted_tweet_id`. Non-matching tweet links and non-status X links (e.g. profiles) fall through as normal links.
    - For all remaining URLs: replace `tco_url` in `text` with `unwound_url or expanded_url or tco_url` instead of deleting it. Collect `TweetLinkPreview` entries whenever `title or description` is present.
    - Normalize whitespace cleanly on lines where a URL was stripped without corrupting intentional newlines (`re.sub(r" +(?=\n)", "", ...)` and collapsing duplicate spaces per line).
  - In `__resolve_content()` (used by `as_text()`): apply the same self-media stripping and `t.co` → `unwound_url or expanded_url` expansion so LLM consumers see real URLs instead of opaque `t.co` hashes.

**Alternative considered:** Performing `[1]` marker substitution inside `TwitterStatusFetcher`. Rejected because `[N]` markers, Policy 1, and preview caps are social-card presentation concerns and belong in the platform-agnostic `social_cards` layer.

### 2. Platform-agnostic link preparation in `features/social_cards/`

Add a small pure helper (e.g., `prepare_post_links` in a focused module `src/features/social_cards/card_links.py`) invoked by `SocialCardOrchestrator` before asset resolution and rendering:

- **URL detection in `post.text`**: Match `https?://\S+` and trim trailing punctuation not belonging to the URL (`.,;:!?` plus unbalanced closing `)]}`).
- **Preview cap**: Slice `post.link_previews` to the first `MAX_LINK_PREVIEWS = 2` entries.
- **Policy 1 check**:
  - Build a normalized set of URLs present in the capped `link_previews`.
  - Check whether there are 1 or 2 URL occurrences in `post.text`, every occurrence is in the capped preview set, and after removing all of them from the end of `post.text` (allowing only whitespace between trailing URLs and the end of string), no URLs remain earlier in the text.
  - **If Policy 1 applies**: strip the trailing URLs and trailing whitespace from `display_text`; produce `link_references = []` and keep the capped `link_previews`.
  - **Otherwise**: deduplicate URLs in reading order to assign 1-based indices (`1..N`), replace each URL occurrence in `display_text` with `[N]`, keep the capped `link_previews`, and produce `link_references: list[SocialLinkReference]`.
- Pass a shallow copy of `post` (via `dataclasses.replace`) with updated `text` and capped `link_previews` into `card_renderer.render()` so `card_width_from_text()` automatically measures the compact `[N]` body text rather than raw long URLs.

### 3. Shared per-render URL shortening with failure short-circuit

In `SocialCardOrchestrator`:
- Maintain a per-`execute()` shortening helper state: a `dict[str, str]` cache (avoiding duplicate Shlink requests when the same URL appears in both `link_previews` and `link_references`) and a `shortener_available: bool = True` flag.
- On `UrlShortener` exception: log a warning, set `shortener_available = False` for the remainder of that card render, and return `None` (or fallback URL) so a downed shortener never stalls a 15-link card for 15× timeout.
- Resolve `SocialLinkReferenceAsset(index, expanded_url, domain, short_url)` for each `SocialLinkReference` and store `link_references: list[SocialLinkReferenceAsset]` on `SocialPostRenderAssets`.

### 4. SVG rendering in `card_template.py`, `link_preview.py`, and `embedded_post.py`

- **Inline markers (`card_template.py`)**:
  - Pass `reference_indices = {ref.index for ref in assets.link_references}` into `_line_to_segments()`.
  - Extend token splitting to recognize `\[(\d+)\]` tokens **only when** `int(match) in reference_indices`.
  - Render matched `[N]` segments at normal `FONT_SIZE_BODY` baseline, bold (`weight = 700` via stroke-based bolding already used in `render_text_segments`), in `_accent_color(theme)`, with **no underline**.
  - Wait: `render_text_segments()` currently takes a single `weight` parameter for the whole line. Extending the segment tuple (or passing optional per-segment weight) lets `[N]` render bold inline alongside regular weight `400` body text cleanly without duplicating rendering code.
- **Link preview cards (`link_preview.py`)**:
  - Render `preview_asset.short_url` (stripped of `https?://`) alongside `preview.domain` on the metadata line (`f"{domain} · {short_display}"` when `short_url` is present and differs from `expanded_url`, truncated to 1 line with `word_wrap_truncate`).
- **References block (`card_template.py`)**:
  - Rendered after dynamic media and photos, directly above the platform footer, only when `assets.link_references` is non-empty.
  - Preceded by a thin horizontal divider (`DIVIDER_OPACITY`, matching the header divider).
  - Single-column layout, **always one link per line**:
    - `[N]` prefix in `_accent_color(theme)` (bold, `FONT_SIZE_REF = 18`, `LINE_HEIGHT_REF = 26`).
    - When `short_url` succeeded: `to.appifyhub.com/slug` in `theme.text_color` (opacity `0.9`), followed by ` · <domain>` in `theme.text_color` (opacity `0.55`).
    - When `short_url` fell back (`None` or equal to `expanded_url`): scheme-stripped `expanded_url` in `theme.text_color` (opacity `0.9`).
    - Remaining width after `[N] ` is enforced with `word_wrap_truncate(..., 1)` so long domains or fallback URLs truncate cleanly with `…` and never overflow `inner_w`.
- **Embedded posts (`embedded_post.py`)**:
  - Remove `_URL_RE.sub("", post.text)`.
  - Strip only the `https?://` prefix from inline URLs (`re.sub(r"https?://", "", post.text)`) so quoted/replied cards display readable domains/paths (`openplzapi.org`) within their existing 4-line `word_wrap_truncate` budget, without footnote collisions or extra Shlink calls.

## Risks / Trade-offs

- **Shlink latency on multi-link posts**: Shortening 12–15 unique URLs calls Shlink once per unique URL. Keeping calls cached per render avoids duplicate calls, and short-circuiting on first error prevents cascading timeouts if Shlink is down. If latency ever becomes noticeable in production, bounded concurrency can be added locally inside `SocialCardOrchestrator` without changing any contracts.
- **Literal `[1]` in a post that also has links**: If a post both contains literal `"[1]"` prose and has at least one link reference, `[1]` matches `reference_indices` and receives accent styling. This is an acceptable, minimal trade-off compared to injecting non-printable sentinel characters into `SocialPost.text`.
- **X API `note_tweet` URLs lack `https://`**: X populates `note_tweet.entities.urls[].expanded_url` with `http://` when authors type bare domains (e.g. `http://openplzapi.org`). Both the shortener (redirect target) and scheme-stripped display domain (`openplzapi.org`) handle `http://` cleanly.
- **Cached `as_text()` entries**: Existing 1-week `ToolsCache` entries under `CACHE_PREFIX` retain prior text until natural expiry; new fetches populate expanded URLs immediately.
