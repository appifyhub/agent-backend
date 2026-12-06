# Proposal

## Why

The external tool library catalogs AI models available to users, but it has fallen behind vendor releases. Several entries point to retired APIs (Perplexity Sonar Chat Completions ended Sep 27, 2026), unsafe aliases (Gemini `-latest` pointers of unknown resolution), or models multiple point-releases behind current. Pricing is stale and a constant name is bugged. This change brings the catalog current against December 2026 vendor offerings and establishes a per-tier versioning rule for future updates.

## What Changes

- **Add** GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Terra (OpenAI gen-6 frontier, mid, and Terra tiers)
- **Delete** all GPT-5.6 entries (every gen-5 flavor has a gen-6 replacement per one-model-per-flavor rule)
- **Add** Claude Fable 5.2, replacing Claude Fable 5.1 (Anthropic gen-5 frontier tier)
- **Add** Gemini 4 Carbon and Gemini 4 Neon (Google gen-4 frontier and fast-reasoning tiers)
- **Add** pinned stable Gemini Flash entries (`gemini-3.8-flash`, `gemini-3.5-flash-lite`) replacing `-latest` aliases
- **Add** Perplexity Agent API `perplexity/sonar` entry replacing four retired Sonar Chat Completions entries
- **Upgrade** Replicate Gemini Omni 1.1 → 1.2 Flash
- **Delete** Perplexity `sonar`, `sonar-pro`, `sonar-reasoning-pro`, `sonar-deep-research` (**BREAKING** — retired API)
- **Delete** Claude Sonnet 4.6 and Claude Opus 4.8 (retiring Feb and May 2027; superseded by gen-5 equivalents)
- **Delete** Claude Fable 5.1 (superseded by 5.2)
- **Delete** Gemini `gemini-flash-lite-latest`, `gemini-flash-latest`, `gemini-pro-latest` aliases (**BREAKING** — unsafe hot-swapped pointers)
- **Delete** Replicate `bytedance/seedream-4` (two major versions behind)
- **Delete** Replicate `google/veo-3.1` and `google/veo-3.1-fast` (deprecated on source API; replaced by Omni)
- **Delete** Replicate `google/gemini-omni-1.1` (superseded by 1.2 Flash)
- **Set** `search_1m_tokens = None` on Google AI and Perplexity entries (unified pricing / new API); removed from Fable 5.2 — Anthropic bills image tokens at standard input rate
- **Fix** `TEXT_EMBEDDING_5_LARGE` constant name → `TEXT_EMBEDDING_3_LARGE` (model is text-embedding-3, not 5)

## Capabilities

No new or modified capabilities. This is a catalog update: model entries, pricing, and provider metadata. All existing tool-type behaviors (chat, reasoning, image gen, video gen, search, embeddings) are unchanged. The Perplexity integration code migration to the Agent API is implementation detail — the capability remains "search-grounded chat via Perplexity."

## Impact

- `src/features/external_tools/external_tool_library.py` — model definitions and `ALL_EXTERNAL_TOOLS` list
- `src/features/external_tools/external_tool.py` — no changes
- `src/features/accounting/usage/usage_tracking_service.py` — no changes
- Token accounting preserves LangChain's normalized usage, including reported zeros
- Test stubs and fixtures — updated model imports and hardcoded IDs
- DB migrations to map deleted model IDs to replacements (existing pattern)
- Perplexity chat and dedicated search use the Agent API through the updated LangChain integration
- No public API surface changes
