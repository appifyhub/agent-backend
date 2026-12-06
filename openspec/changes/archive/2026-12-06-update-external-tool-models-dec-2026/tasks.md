# Tasks

## 1. OpenAI models — one per flavor

- [x] 1.1 Add `GPT_6_2_ASTRA` (`gpt-6.2-astra`) — frontier, $8/$40 per 1M, with pricing URL comment
- [x] 1.2 Add `GPT_6_2_SOL` (`gpt-6.2-sol`) — mid tier, $2/$10 per 1M, with pricing URL comment
- [x] 1.3 Replace `GPT_5_6_TERRA` → `GPT_6_1_TERRA` (`gpt-6.1-terra`) — Terra tier, $1/$5 per 1M (short context standard), with pricing URL comment
- [x] 1.4 Delete `GPT_5_6_LUNA`, `GPT_5_6_SOL` (every gen-5 flavor has a gen-6 replacement; Terra handled in 1.3)
- [x] 1.5 Fix `TEXT_EMBEDDING_5_LARGE` constant name → `TEXT_EMBEDDING_3_LARGE`

## 2. Anthropic models — one per flavor

- [x] 2.1 Add `CLAUDE_5_2_FABLE` (`claude-fable-5-2`) — $8/$40 per 1M, with pricing URL comment
- [x] 2.2 Delete `CLAUDE_5_1_FABLE` (superseded by 5.2)
- [x] 2.3 Delete `CLAUDE_4_6_SONNET` (superseded by `claude-sonnet-5-5`)
- [x] 2.4 Delete `CLAUDE_4_8_OPUS` (superseded by `claude-opus-5-5`)

## 3. Google AI models — one per flavor, `search_1m_tokens = None`

- [x] 3.1 Add `GEMINI_4_CARBON` (`gemini-4-carbon`) — frontier, $4/$20, `web_search_query = 1.4`, `search_1m_tokens = None`, with pricing URL comment
- [x] 3.2 Add `GEMINI_4_NEON` (`gemini-4-neon`) — fast reasoning, $3/$15, `web_search_query = 1.4`, `search_1m_tokens = None`, with pricing URL comment
- [x] 3.3 Add `GEMINI_3_8_FLASH` (`gemini-3.8-flash`) — current Flash, $1.50/$7.50, `web_search_query = 1.4`, `search_1m_tokens = None`, with pricing URL comment
- [x] 3.4 Add `GEMINI_3_5_FLASH_LITE` (`gemini-3.5-flash-lite`) — current Flash-Lite, $0.30/$2.50, `search_1m_tokens = None`, with pricing URL comment
- [x] 3.5 Delete `GEMINI_FLASH_LITE_LATEST`, `GEMINI_FLASH_LATEST`, `GEMINI_PRO_LATEST` (unsafe aliases)
- [x] 3.6 Set `search_1m_tokens = None` on Nano Banana entries (unified pricing)

## 4. Perplexity models — one model, no `search_1m_tokens`

- [x] 4.1 Add `SONAR` (`perplexity/sonar`) — Agent API, $0.25/$2.50, `web_search_query = 0.25`, `search_1m_tokens = None`, with pricing URL comment
- [x] 4.2 Delete `SONAR_PRO`, `SONAR_REASONING_PRO`, `SONAR_DEEP_RESEARCH` (retired API)

## 5. Replicate models

- [x] 5.1 Add `VIDEO_GEN_GEMINI_OMNI_1_2_FLASH` (`google/gemini-omni-1.2-flash`), with pricing URL comment
- [x] 5.2 Delete `VIDEO_GEN_GEMINI_OMNI_1_1`
- [x] 5.3 Delete `VIDEO_GEN_VEO_3_1` and `VIDEO_GEN_VEO_3_1_FAST`
- [x] 5.4 Delete `IMAGE_SEEDREAM_4`

## 6. Update `ALL_EXTERNAL_TOOLS` and DB migrations

- [x] 6.1 Update `ALL_EXTERNAL_TOOLS` list to match new model set
- [x] 6.2 Migration rename mapping (user generates migration):
  - `gpt-5.6-luna` → `gpt-6-luna`
  - `gpt-5.6-terra` → `gpt-6.1-terra`
  - `gpt-5.6-sol` → `gpt-6.2-sol`
  - `claude-sonnet-4-6` → `claude-sonnet-5-5`
  - `claude-opus-4-8` → `claude-opus-5-5`
  - `claude-fable-5-1` → `claude-fable-5-2`
  - `gemini-flash-lite-latest` → `gemini-3.5-flash-lite`
  - `gemini-flash-latest` → `gemini-3.8-flash`
  - `gemini-pro-latest` → `gemini-4-carbon`
  - `sonar`, `sonar-pro`, `sonar-reasoning-pro`, `sonar-deep-research` → `perplexity/sonar`
  - `google/veo-3.1` → `google/gemini-omni-1.2-flash`
  - `google/veo-3.1-fast` → `google/gemini-omni-1.2-flash`
  - `google/gemini-omni-1.1` → `google/gemini-omni-1.2-flash`
  - `bytedance/seedream-4` → `bytedance/seedream-4.5`
  - `black-forest-labs/flux-2-pro`, `black-forest-labs/flux-2-max` → `black-forest-labs/flux-3-image`
- [x] 6.3 Generate migration: `./tools/db_generate_migration -y --name model_updates_dec_2026`
- [x] 6.4 Apply migration: `./tools/db_apply_migration`

## 7. Verify

- [x] 7.1 Ruff + spacing on all changed files
- [x] 7.2 Focused tests: `pipenv run pytest test/features/external_tools/ test/features/accounting/ -v`
- [x] 7.3 Full offline suite: `pipenv run pytest -v`

## 8. Perplexity Agent API

- [x] 8.1 Bind the Agent API's built-in `web_search` tool through LangChain, render returned sources, and bill only the provider-reported search invocations.
