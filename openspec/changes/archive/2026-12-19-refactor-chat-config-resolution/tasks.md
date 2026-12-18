# Tasks

## 1. Move delivery chat resolution in one cutover

- [x] 1.1 Register `di.chat_config_service`, add optional `author_id` filtering to `ChatMessageRepository.get_latest_by_chat`, and move the three operations and private history lookup into `ChatConfigService`. Move the window duration to `integration_config.py`. Verify through `di_for_tests()` that resolution uses the explicit user and returns the results in [the design](design.md) without changing the DI target.
- [x] 1.2 Migrate `CliNotifyService`, `CliAccessService`, `PurchaseService` and `CreditTransferService`. Verify explicit versus automatic platform selection, missing destinations, purchaser scope and transfer recipient versus payer through the offline caller tests and focused smoke checks where needed.
- [x] 1.3 Migrate `ChatAgent`, `CommandProcessor` and both settings/help calls in `llm_tool_library`. Verify private delivery and missing-ID behavior with distinct Telegram user and chat IDs. Remove the old integration functions and obsolete imports; confirm no old imports, aliases or calls remain in source or tests.
- [x] 1.4 Move the notification resolution cases into `ChatConfigServiceTest`, adding coverage for the required lookup's missing-chat error, lack of a privacy filter, clock-frozen 24-hour cutoff, Telegram tie, WhatsApp-with-empty-Telegram selection, and non-author message filtering. Add repository coverage for `author_id` filtering.
- [x] 1.5 Run repository-wide `pipenv run ruff check` and `pipenv run python tools/check_spacing.py`, and run the full offline `pipenv run pytest -v` suite. Report results and stop for review.
