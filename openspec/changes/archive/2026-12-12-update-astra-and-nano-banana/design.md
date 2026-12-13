# Design

## Context

The catalog drives model selection. Astra also appears in the chat factory's reasoning and temperature policies. Replicate image generation converts shared image settings into a model-specific allowlist; an unregistered model can receive unrelated fields. Output accounting supports 1K, 2K and 4K.

## Goals / Non-Goals

Keep Astra's routing and saved choices intact. Use the existing Replicate generation and accounting paths. Do not introduce a second Astra entry, a direct Gemini model, new preset defaults, 8K billing or new user controls.

## Decisions

- Replace the Astra constant and catalog entry, including both chat factory policy sets. Use low reasoning effort and omit temperature. [OpenAI's rates](https://developers.openai.com/api/docs/models/gpt-6.3-astra) match the current estimate: average short/long input ($8/$16) and output ($40/$60) per million, giving 1,200 and 5,000 credits respectively. No change to Sol.
- Register `IMAGE_GOOGLE_NANO_BANANA_3` separately from 2.1 and Pro. [Replicate pricing](https://replicate.com/google/nano-banana-3) is $0.0336/$0.0504/$0.1134 per 1K/2K/4K image, or 3.36/5.04/11.34 credits. Do not send 8K: the existing output cost model cannot bill it correctly.
- Reuse the Nano Banana resolution conversion, not the 2.1 allowlist. Map the prompt unchanged, ordered reference URLs to optional `image_input`, resolved ratio to `aspect_ratio`, normalized size to uppercase `resolution`, and PNG to `output_format`. Use the 2.1 application cap of 14 references; [Replicate's schema](https://replicate.com/google/nano-banana-3/api) declares an array without a maximum. Omit search and safety flags. Leave `thinking_level` (`high`) and `transparent_background` (`false`) to the provider rather than adding new shared fields.

## Risks / Trade-offs

- Stale selections could silently fall back to another model. Migrate exact IDs rather than keeping a runtime alias.
- A live smoke test validates provider access and request shape, not application routing or charges. Cover those offline. Use the ignored `scratchpad.py` with local platform credentials for one low-effort OpenAI chat completion and one 1K Replicate prediction, without retries or database writes. Report only status and non-sensitive result metadata.

## Migration Plan

Check Alembic imports and ask the user to generate a revision. Follow the December migration pattern for `simulants` by replacing exact `gpt-6.2-astra` matches in the four applicable tool-choice columns. Do not rewrite usage records or image selections. Coordinate the catalog deployment with user-approved migration application. On rollback reverse the Astra mapping with the old catalog; revert any new NB3 selections before removing the option.
