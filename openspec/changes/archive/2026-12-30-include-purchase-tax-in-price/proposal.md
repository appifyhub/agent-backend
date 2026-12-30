# Proposal

## Why

Gumroad's webhook `price` field always excludes tax—and starting February 1, 2027, Gumroad moves VAT/tax inside the listed price for buyers outside the US and Canada (sending e.g. `price = 833` and `tax_cents = 167` on a $10.00 sale), while US/Canada sales continue adding `tax_cents` on top of `price`. Recording only `payload.price` understates what buyers actually paid whenever tax applies, and a pre-existing field-name mismatch (`discover_fee_charge` vs Gumroad's `discover_fee_charged`) silently drops Gumroad Discover fee flags.

## What Changes

- **Gumroad webhook payload (`GumroadPingPayload`)**:
  - Add `tax_cents: int = 0` with integer coercion that safely treats omitted, `None`, or empty-string (`""`) values as `0`.
  - Accept Gumroad's actual `discover_fee_charged` webhook parameter (while retaining alias compatibility for `discover_fee_charge` on the persisted/API model so existing database columns and API clients do not break).
- **Purchase persistence and domain model (`PurchaseRecordDB`, `PurchaseRecord`, `purchase_record_mapper`, Alembic migration)**:
  - Add non-nullable `tax_cents` (`Integer`, default `0`, `server_default = "0"` for existing historical rows) to `purchase_records` and expose `tax_cents: int = 0` on `PurchaseRecord`.
- **Tax-inclusive purchase price and net revenue aggregates (`PurchaseService`, `PurchaseRecordRepository`)**:
  - Store `record.price = payload.price + payload.tax_cents` (always the full tax-inclusive amount paid by the buyer in USD cents) and `record.tax_cents = payload.tax_cents`.
  - Update `PurchaseRecordRepository.save()` to update `existing.tax_cents` on duplicate/refund webhook deliveries.
  - Keep `total_cost_cents = SUM(price)` (full tax-inclusive amount paid across non-refunded purchases) and update `total_net_cost_cents = SUM(price - tax_cents - gumroad_fee - affiliate_credit_amount_cents)` (both overall and per-product) so collected government tax is not counted as net seller revenue.
- **API documentation and tests**:
  - Document `tax_cents` and clarify tax-inclusive `price`, `total_cost_cents`, and `total_net_cost_cents` semantics in `docs/open-api-docs.yaml`.
  - Add unit and repository/controller test coverage for tax-inclusive pricing (tax-on-top, tax-included-in-listed-price, zero/empty tax, upsert/refund, net aggregates, and `discover_fee_charged` ingestion).

## Capabilities

### New Capabilities

- `purchase-accounting`: Gumroad Ping purchase ingestion (including `tax_cents` and `discover_fee_charged`), tax-inclusive `price` persistence, `tax_cents` storage, and gross/net purchase aggregate calculations.

### Modified Capabilities

<!-- None: no existing canonical specs in openspec/specs/ cover purchases. -->

## Impact

- **API & payload models**: `src/api/model/gumroad_ping_payload.py`, `docs/open-api-docs.yaml`.
- **Database & Alembic**: `src/db/model/purchase_record.py` and a new Alembic migration adding non-nullable `tax_cents` (`server_default = "0"`) to `purchase_records`.
- **Domain, mapper, repository & service**: `src/features/accounting/purchases/purchase_record.py`, `src/features/accounting/purchases/purchase_record_mapper.py`, `src/features/accounting/purchases/purchase_record_repo.py`, `src/features/accounting/purchases/purchase_service.py`.
- **Tests & stubs**: `test/stubs/api.py`, `test/stubs/db.py`, `test/stubs/domain.py`, `test/api/test_gumroad_controller.py`, `test/api/test_purchases_controller.py`, `test/features/accounting/purchases/test_purchase_record_mapper.py`, `test/features/accounting/purchases/test_purchase_record_repo.py`, `test/features/accounting/purchases/test_purchase_service.py`.
- **Downstream compatibility**: Additive `tax_cents` field on `PurchaseRecord` JSON responses; `discover_fee_charge` and `total_net_cost_cents` remain present so `abot-web` can roll out independently without breaking.
