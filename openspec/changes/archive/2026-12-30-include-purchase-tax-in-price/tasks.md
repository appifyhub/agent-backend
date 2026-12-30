# Tasks

## 1. Webhook Payload and Persistence Models

- [x] 1.1 Update `GumroadPingPayload` in `src/api/model/gumroad_ping_payload.py` to add `tax_cents: int = 0` (coercing `None` or `""` to `0` on optional cent fields) and accept `discover_fee_charged` via `AliasChoices("discover_fee_charged", "discover_fee_charge")` on `discover_fee_charge`.
- [x] 1.2 Add non-nullable `tax_cents = Column(Integer, nullable = False, default = 0)` to `PurchaseRecordDB` in `src/db/model/purchase_record.py`, add `tax_cents: int = 0` to `PurchaseRecord` in `src/features/accounting/purchases/purchase_record.py`, and map `tax_cents` in `src/features/accounting/purchases/purchase_record_mapper.py`.
- [x] 1.3 Verify `PurchaseRecordDB` is imported in `src/db/alembic/env.py`, ask the user to generate the Alembic migration via `./tools/db_generate_migration -y` (ensuring `server_default = "0"` on `tax_cents` for existing rows), and ask before applying via `./tools/db_apply_migration`.

## 2. Tax-Inclusive Recording and Aggregates

- [x] 2.1 Update `PurchaseService.record_purchase()` in `src/features/accounting/purchases/purchase_service.py` to persist `price = payload.price + payload.tax_cents` and `tax_cents = payload.tax_cents`.
- [x] 2.2 Update `PurchaseRecordRepository` in `src/features/accounting/purchases/purchase_record_repo.py` to persist `existing.tax_cents = record.tax_cents` on upsert and subtract `filtered_subquery.c.tax_cents` in both overall and per-product `total_net_cost_cents` queries while keeping `total_cost_cents = SUM(price)`.

## 3. API Docs, Tests, and Verification

- [x] 3.1 Update `docs/open-api-docs.yaml` to add `tax_cents` to the `PurchaseRecord` schema (`required` and `properties`) and clarify tax-inclusive `price`, `total_cost_cents`, and tax-adjusted `total_net_cost_cents` descriptions.
- [x] 3.2 Update purchase stubs (`test/stubs/api.py`, `test/stubs/db.py`, `test/stubs/domain.py`) and expand tests in `test/api/test_gumroad_controller.py`, `test/api/test_purchases_controller.py`, `test/features/accounting/purchases/test_purchase_record_mapper.py`, `test/features/accounting/purchases/test_purchase_record_repo.py`, and `test/features/accounting/purchases/test_purchase_service.py` covering tax-on-top, tax-included-in-listed-price, omitted/empty `tax_cents`, upsert/refunds, net aggregates, and `discover_fee_charged` ingestion.
- [x] 3.3 Run `pipenv run ruff check --fix` and `pipenv run python tools/check_spacing.py --fix` on all modified Python files, and run `pipenv run pytest -v` offline to verify all tests pass.
