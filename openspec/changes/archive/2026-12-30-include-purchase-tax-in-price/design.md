# Design

## Context

`abot-backend` ingests `application/x-www-form-urlencoded` Gumroad Ping webhooks at `POST /webhooks/gumroad/ping/{auth_token}` (`src/main.py`), validates them with `GumroadPingPayload` (`src/api/model/gumroad_ping_payload.py`), persists rows in `purchase_records` (`PurchaseRecordDB`), and serves user purchase lists and aggregates at `GET /user/{user_id}/purchases` and `GET /user/{user_id}/purchases/stats`. See `proposal.md` for motivation.

Credit allocation (`PurchaseService`) never inspects `price`—credits come solely from `config.products[product_id].credits * quantity`. However, `PurchaseRecord.price` and `PurchaseAggregates.total_cost_cents` are displayed directly to buyers in `abot-web` as the purchase price and "Total Paid", while `total_net_cost_cents` currently subtracts `gumroad_fee` and `affiliate_credit_amount_cents` from `price`.

## Goals / Non-Goals

**Goals:**
- Always persist `PurchaseRecord.price` as the full tax-inclusive amount paid by the buyer in USD cents, regardless of whether Gumroad added tax on top or embedded tax inside the listed price.
- Persist `tax_cents` as a dedicated non-nullable integer column so the API exposes tax paid per purchase and `total_net_cost_cents` remains exact net seller revenue.
- Fix the `discover_fee_charged` webhook field binding without breaking existing database column names or API response contracts.

**Non-Goals:**
- Backfilling `tax_cents` for historical `purchase_records` rows via Gumroad's OAuth REST API (not integrated in `abot-backend`).
- Multi-currency buyer-presentment storage (all monetary columns remain canonical USD cents, matching Gumroad Ping's monetary fields).
- Changing credit allocation or license-key binding rules.

## Decisions

### 1. Compute tax-inclusive price from `payload.price + payload.tax_cents` (not `price_including_listed_tax_cents`)
- **Choice**: Add `tax_cents: int = 0` to `GumroadPingPayload` and compute `record.price = payload.price + payload.tax_cents` in `PurchaseService.record_purchase()`.
- **Rationale**: Per Gumroad's Ping and Sales API documentation, `price` is always pre-tax USD cents and `tax_cents` is always the actual tax collected in USD cents (`0` when untaxed). By contrast, `price_including_listed_tax_cents` equals `price` whenever tax was added on top (omitting tax for all US/Canada sales and all pre-Feb 1, 2027 sales) and still includes uncharged listed tax when a B2B buyer supplies a valid VAT ID. `price + tax_cents` equals the true tax-inclusive USD cents paid by the buyer in every region before and after Feb 1, 2027.
- **Alternatives considered**:
  - *Use `price_including_listed_tax_cents`*: Rejected because it drops add-on sales tax/VAT and overstates tax-exempt B2B reverse-charge sales.
  - *Keep `purchase_records.price` pre-tax and add tax only in frontend*: Rejected because every `price` and `total_cost_cents` consumer in the API and UI treats `price` as the full price paid.

### 2. Non-nullable `tax_cents` column (`default = 0`, `server_default = "0"`)
- **Choice**: Add `tax_cents = Column(Integer, nullable = False, default = 0)` on `PurchaseRecordDB` (with `server_default = "0"` in the Alembic migration) and `tax_cents: int = 0` on `PurchaseRecord`. Coerce `None` or `""` to `0` in `GumroadPingPayload` before integer parsing.
- **Rationale**: Gumroad's schema types `tax_cents` as non-null `number` (`0` on untaxed sales), and `x-www-form-urlencoded` has no `null` primitive. Using a non-nullable integer matches `gumroad_fee` and `affiliate_credit_amount_cents`, keeps SQL aggregate arithmetic free of `COALESCE` NULL traps, and migrates existing rows cleanly without downtime.
- **Alternatives considered**:
  - *Nullable `tax_cents`*: Rejected because Gumroad never sends `null` and nullable arithmetic complicates SQL aggregates and client rendering for no semantic benefit.

### 3. Keep `total_net_cost_cents` and subtract `tax_cents`
- **Choice**: Update `PurchaseRecordRepository.get_aggregates_by_user()` (both top-level and `by_product`) to compute `func.sum(price - tax_cents - gumroad_fee - affiliate_credit_amount_cents)`.
- **Rationale**: Since `price` now stores `payload.price + payload.tax_cents`, subtracting `tax_cents` restores `payload.price - gumroad_fee - affiliate_credit_amount_cents`—the exact net proceeds after Gumroad remits tax and deducts platform/affiliate fees—while preserving full API backwards compatibility during independent `abot-backend` and `abot-web` deployments.

### 4. Accept `discover_fee_charged` via Pydantic validation alias
- **Choice**: Keep the internal attribute, DB column, and API response field named `discover_fee_charge`, and configure `GumroadPingPayload.discover_fee_charge` with `Field(default = False, validation_alias = AliasChoices("discover_fee_charged", "discover_fee_charge"))`.
- **Rationale**: Fixes the bug at the Gumroad webhook boundary where Gumroad posts `discover_fee_charged`, requires zero DB column renames, preserves existing test stubs using `discover_fee_charge`, and avoids breaking `abot-web` during rolling deploys.

## Risks / Trade-offs

- **[Historical rows lack pre-migration tax breakdown]** → Existing rows get `tax_cents = 0` via `server_default = "0"` and keep their previously stored `price`, so historical `total_net_cost_cents` and `total_cost_cents` values do not shift unexpectedly on deploy.
- **[Empty string form fields in synthetic/test pings]** → Guard optional integer coercion (`tax_cents`, `gumroad_fee`, `affiliate_credit_amount_cents`) so `""` or `None` coerces to `0` rather than raising a 422 validation error on webhook delivery.
- **[Independent backend/frontend rollout]** → Adding `tax_cents` to `PurchaseRecord` and keeping `discover_fee_charge` + `total_net_cost_cents` intact makes the backend deployment strictly additive and safe to deploy before `abot-web`.

## Migration Plan

1. Verify `PurchaseRecordDB` remains imported in `src/db/alembic/env.py`.
2. Add `tax_cents` to `PurchaseRecordDB` and ask the user to run `./tools/db_generate_migration -y` (ensuring `server_default = "0"` is present on `add_column` so non-empty `purchase_records` tables migrate cleanly on PostgreSQL), and `./tools/db_apply_migration` when approved.
3. Deploy `abot-backend` before or independently of `abot-web`; rollback (if ever needed) simply drops `tax_cents` via Alembic downgrade.
