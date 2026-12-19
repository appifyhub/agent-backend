# Proposal

## Why

Social post cards currently drop all external links from tweet body text whenever those links do not produce an Open Graph preview card—most visibly on long `note_tweet` posts where X API v2 omits `title`/`description`/`images` from `note_tweet.entities.urls`—leaving dangling punctuation and losing the core content of link-list posts (GitHub issue #454). Embedded quoted/replied posts also strip all `http(s)://` URLs unconditionally, and the Twitter domain check uses a raw substring match that misclassifies unrelated domains ending in `x.com`.

## What Changes

- Preserve external URLs on social post cards instead of unconditionally deleting them when no link preview is produced.
- Introduce baseline contrast-colored inline reference markers (`[1]`, `[2]`, …) in the main post body paired with a single-column, newline-separated reference list below the post's media and preview cards, shortening each link through `UrlShortener` (`to.appifyhub.com`) alongside its destination domain.
- Apply Policy 1 for trailing preview-only links: omit external URLs from the body text only when all external links in the post sit at the trailing end and render as link preview cards; surface the shortened URL on link preview cards.
- Cap rendered link preview cards at the first 2 eligible external links.
- Remove blind `_URL_RE` stripping from embedded (quoted/replied) posts and render kept external links inline as clean scheme-less URLs without footnote numbering collisions.
- Fix Twitter/X domain classification in `TwitterStatusFetcher` to match parsed hostnames instead of substrings, and expand `t.co` links (while stripping self-media links) in `TwitterStatusFetcher.as_text()`.

## Capabilities

### New Capabilities

- `social-card-links`: Inline link referencing, Policy 1 trailing-preview stripping, capped link preview selection, shortened reference list rendering, and embedded-post inline URL display in social post cards.
- `tweet-url-processing`: Twitter/X entity URL classification, hostname matching, structured link extraction, and `t.co` expansion for text output in `TwitterStatusFetcher`.

### Modified Capabilities

<!-- None: no existing canonical specs in openspec/specs/ are modified. -->

## Impact

- **Fetcher**: `src/features/web_browsing/twitter_status_fetcher.py` (`TweetData`, `TweetLinkPreview`, `__process_urls`, `__resolve_content`).
- **Social cards**: `src/features/social_cards/social_card_models.py`, `src/features/social_cards/providers/twitter_social_post_provider.py`, `src/features/social_cards/social_card_orchestrator.py`, `src/features/social_cards/card_template.py`, `src/features/social_cards/link_preview.py`, `src/features/social_cards/embedded_post.py`.
- **Tests**: `test/features/web_browsing/test_twitter_status_fetcher.py`, `test/features/social_cards/test_social_card_orchestrator.py`, `test/features/social_cards/test_platform_agnostic_social_cards.py`, and shared stubs in `test/stubs/external.py` / `test/stubs/domain.py`.
- **External integrations**: Reuses existing `UrlShortener` (`to.appifyhub.com`, 365-day TTL, graceful fallback on error); no new services, credentials, or schema migrations.
