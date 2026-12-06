# Design

## Context

The external tool library (`external_tool_library.py`) is a flat catalog of `ExternalTool` dataclass instances grouped by provider, collected in `ALL_EXTERNAL_TOOLS`. Each entry carries an `id` (the vendor model ID string), a display `name`, a `provider` reference, a list of `ToolType` enum values, and a `CostEstimate`. The catalog has no versioning or deprecation mechanism — entries are simply present or absent. DB migrations map deleted model IDs to replacements when entries are removed.

Perplexity chat and dedicated web search use the Agent API through LangChain. Search binds the built-in `web_search` tool and renders the sources returned by `ChatPerplexity`. Its Responses conversion preserves token counts and sources but drops tool usage; the search model retains `usage.tool_calls_details.search_web.invocation` from that same SDK response before it is discarded.

## Goals / Non-Goals

**Goals:**
- Align the catalog with vendor model availability as of December 2026
- Replace unsafe Gemini `-latest` aliases with pinned stable model IDs
- Add Gemini 4 Hydrogen alongside Gemini 3.8 Flash.
- Replace retired Perplexity Sonar entries with the Agent API model ID
- Apply the one-model-per-flavor rule: keep exactly one entry per model tier (Luna, Sol, Astra, Terra, Carbon, Neon, Flash, Flash-Lite, Fable, Haiku, Opus, Sonnet, Sonar). Always pick the absolute latest point-release available for that flavor. Do not keep multiple generations of the same flavor.
- Set `search_1m_tokens = None` on Google AI and Perplexity entries (unified pricing / new API). Removed from Fable 5.2 — Anthropic bills image tokens at standard input rate.
- Include canonical pricing URLs as inline comments above each changed/added entry
- Fix the `TEXT_EMBEDDING_5_LARGE` constant name bug

**Non-Goals:**
- Adding Seedream 5.5, Seedance 2.5 Flash, or Flux 3.1 (not on Replicate yet)
- Adding Grok 4.8 (not released)
- Adding Gemini 4 Argon (deprecated Dec 15)
- Changing the public API or billing policy

## Decisions

### One-model-per-flavor rule

Exactly one entry per model tier across all generations. Pick the absolute latest point-release available for that flavor. When two generations of the same flavor are both alive, keep only the newer one.

```
Tier       Keep             Replaces         Delete
Luna       gpt-6-luna       (was already)    gpt-5.6-luna
Sol        gpt-6.2-sol      gpt-5.6-sol      —
Astra      gpt-6.2-astra    (new tier)       —
Terra      gpt-6.1-terra    gpt-5.6-terra    —
```

GPT-6.1 Terra replaces GPT-5.6 Terra. GPT-6 Luna was already the latest Luna (no gen-6.1/6.2 Luna exists). No GPT-5.6 models survive.

### Gemini aliases → pinned IDs

`gemini-flash-lite-latest`, `gemini-flash-latest`, and `gemini-pro-latest` are hot-swapped by Google with two weeks' notice and no published current resolution. They are replaced with:

| Old alias                  | Replacement             | Rationale                                    |
|----------------------------|-------------------------|----------------------------------------------|
| `gemini-flash-lite-latest` | `gemini-3.5-flash-lite` | Stable, no shutdown date, $0.30/$2.50        |
| `gemini-flash-latest`      | `gemini-3.8-flash`      | Current Flash, stable, $1.50/$7.50 (standard)|
| `gemini-pro-latest`        | `gemini-4-carbon`       | Closest to old Pro-tier positioning          |

### Perplexity: four models → one

The retired Chat Completions API had four model IDs. The Agent API collapses them into a single `perplexity/sonar` model. Pro, reasoning, and deep research are now configuration parameters (effort levels, search depth) on the same model, not separate entries.

Provider pricing is $0.25 input and $2.50 output per 1M tokens; standard search is $0.0025 per invocation. App charges use the catalog's credit rates and the actual invocation count.

### Gemini 4 pricing: unified input rate

Gemini 4 (and 3.x Flash) bill all input modalities — text, image, video, audio — at a single per-token rate. There is no separate image/video token rate.

### `search_1m_tokens` field: stays on `CostEstimate`

The field is dead for **Google AI** (unified input pricing since Gemini 3.x), **Perplexity** (new Agent API bills search via `web_search_query`, not token rates), and **Anthropic** (image tokens are billed at the standard input rate — no separate vision surcharge).

Scope: `search_1m_tokens = None` on all Google AI entries (including Nano Banana), the new Perplexity `perplexity/sonar`, and the new `claude-fable-5-2`. Existing Anthropic entries still have it as dead code (never triggered — only Perplexity produces `search_tokens`). The field itself stays on `CostEstimate`.

### Pricing: highest available rate

All cost estimates use the highest published non-introductory rate:
- Gemini 4 Carbon: $4/$20 (post-Dec 1 standard, not the $2/$10 intro)
- Gemini 3.8 Flash: $1.50/$7.50 (standard from Jan 1, not the $0.75/$3.75 intro)
- No discounts, flex, or batch pricing applied

### Pricing URLs

Each new or changed model entry carries an inline comment with its canonical pricing URL for auditability. Example:

```python
# Pricing: https://developers.openai.com/api/docs/pricing (GPT-6.2 section)
GPT_6_2_SOL = ExternalTool(...)
```

## Risks / Trade-offs

- **All GPT-5.6 models deleted.** Every gen-5 flavor has a gen-6 replacement. Users are migrated to the gen-6 equivalent per flavor.
- **Gemini 4 Carbon price doubled on Dec 1.** The $4/$20 rate is used. Users who previously selected a Gemini model will see higher per-token costs.
- **Replicate Veo entries deleted.** Veo is deprecated on the Gemini API in favor of Omni. Replicate still hosts the models, but they are dead-end. Users are migrated to `gemini-omni-1.2-flash`.
- **Flux 3.1, Seedream 5.5, Seedance 2.5 Flash, Grok 4.8 are not added.** None are available on their respective platforms (Replicate, xAI API) as of Dec 4, 2026. They can be added in a future catalog update when they ship.
