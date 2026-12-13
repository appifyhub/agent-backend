# Proposal

## Why

Users who chose Astra should get GPT 6.3 without having to reconfigure their simulants. Replicate users should be able to select Nano Banana 3 without losing access to earlier image models.

## What Changes

- **BREAKING** Replace `gpt-6.2-astra` with `gpt-6.3-astra` for chat, reasoning, copywriting and vision. Migrate saved selections; new requests must use the new ID.
- Add `google/nano-banana-3` for Replicate image generation and reference-based editing at the existing image sizes. Keep presets, other image models and direct Google AI options unchanged.
- Check compatibility with one live request per model from the ignored local scratchpad. Keep automated tests offline.

## Capabilities

### New Capabilities

- `model-selection`: Which Astra model users can select and how saved choices survive replacement.

### Modified Capabilities

- `replicate-generation`: Nano Banana 3 generation, reference inputs and resolution-based costs.

## Impact

The external tool catalog, OpenAI chat factory, Replicate image parameter mapping, focused tests and a data-only Alembic migration are affected. No new dependency, API field or change to historical usage is required.
