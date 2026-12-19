# Tasks

## 1. Tweet URL Processing (`TwitterStatusFetcher`)

- [x] 1.1 Replace substring Twitter/X domain matching with parsed-hostname classification (`x.com`, `twitter.com`, and subdomains) and preserve non-`www.` subdomains when extracting link domains in `src/features/web_browsing/twitter_status_fetcher.py`
- [x] 1.2 Update `TwitterStatusFetcher.__process_urls` so only self-referencing media URLs and the selected quoted-tweet URL are stripped, replacing all remaining `t.co` URLs in `TweetData.text` with their unwound/expanded URLs while preserving newlines and trimming stripped-line trailing spaces
- [x] 1.3 Update `TwitterStatusFetcher.__resolve_content` (`as_text()`) to strip self-referencing media `t.co` URLs and expand remaining `t.co` URLs to their unwound/expanded destinations

## 2. Social Card Link Preparation & Orchestration

- [x] 2.1 Add `SocialLinkReference` and `SocialLinkReferenceAsset` to `src/features/social_cards/social_card_models.py` and add `link_references` to `SocialPostRenderAssets` (defaulting to an empty list)
- [x] 2.2 Implement platform-agnostic link preparation (`src/features/social_cards/card_links.py`) covering URL detection with trailing-punctuation trimming, capping `link_previews` to the first 2 eligible entries, Policy 1 trailing preview-only stripping, and deduplicated reading-order `[N]` marker assignment
- [x] 2.3 Update `SocialCardOrchestrator` (`src/features/social_cards/social_card_orchestrator.py`) to apply link preparation before asset resolution/rendering, reuse a per-render URL-shortening cache across previews and references, and short-circuit remaining shortener calls after an error while falling back cleanly

## 3. Social Card SVG Rendering

- [x] 3.1 Update `src/features/social_cards/card_utils.py` and `src/features/social_cards/card_template.py` so `[N]` markers matching `assets.link_references` render at body text baseline in bold contrast/accent color without underline, while literal bracketed numbers without matching references stay plain text
- [x] 3.2 Render the single-column, newline-separated references section in `src/features/social_cards/card_template.py` (below previews and media, above the platform footer) with contrast-colored `[N]`, shortened URL + muted domain (or truncated scheme-stripped fallback URL)
- [x] 3.3 Update `src/features/social_cards/link_preview.py` to display `short_url` alongside `domain` on link preview metadata lines (truncated to one line)
- [x] 3.4 Update `src/features/social_cards/embedded_post.py` to remove `_URL_RE` deletion and display remaining inline URLs with only the `http(s)://` scheme stripped

## 4. Tests & Verification

- [x] 4.1 Update existing assertions and add minimal, non-redundant tests in `test/features/web_browsing/test_twitter_status_fetcher.py`, `test/features/social_cards/test_social_card_orchestrator.py`, and `test/features/social_cards/test_platform_agnostic_social_cards.py` (updating shared stubs in `test/stubs/` if needed)
- [x] 4.2 Run offline tests (`pipenv run pytest -v`), Ruff (`pipenv run ruff check --fix`), spacing (`pipenv run python tools/check_spacing.py --fix`), and visual smoke rendering on issue #454 tweets via `scratchpad.py`
