# Tasks

## 1. Provider compatibility

- [x] 1.1 Verify live access once using the gitignored `scratchpad.py` and local platform keys. One `gpt-6.3-astra` chat completion returned a nonempty answer (15 total tokens); one `google/nano-banana-3` 1K prediction succeeded and returned an image URL. Do not repeat paid calls during application.

## 2. Astra replacement

- [x] 2.1 Replace `GPT_6_2_ASTRA` in the catalog and both factory policies. Update existing catalog and `test_langchain_factory.py` coverage to verify only 6.3 is offered for the same four purposes, with low reasoning and no temperature.
- [x] 2.2 Check Alembic imports, generate `8543b327c2b2_models_patch_dec_2026.py` and add forward and reverse Astra choice updates. Verify mixed selections and unchanged usage on isolated data, apply with approval and confirm the database is at head.

## 3. Replicate Nano Banana 3

- [x] 3.1 Register the image tool with its reference cap, pricing URL and three resolution rates. Verify selection alongside 2.1 and Pro, unchanged presets and matching estimates and charges in focused offline catalog and accounting tests.
- [x] 3.2 Extend the Replicate allowlist and resolution mapping. Cover prompt-only defaults, ordered reference edits, explicit ratios, all three sizes and exclusion of unsupported fields in `test_image_api_utils.py`.

## 4. Integration checks

- [x] 4.1 Run `pipenv run ruff check --fix` and `pipenv run python tools/check_spacing.py --fix` on changed Python files and `pipenv run pytest -v` on affected offline test modules; require all to pass.
