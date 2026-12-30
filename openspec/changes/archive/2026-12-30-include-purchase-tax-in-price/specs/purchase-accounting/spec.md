# Spec Delta

## Purpose

Ingests Gumroad sale and refund webhook payloads, persists tax-inclusive buyer prices alongside collected tax and fee breakdowns, and computes user-facing purchase records and gross/net purchase aggregates.

## ADDED Requirements

### Requirement: Tax-inclusive purchase price recording
The system SHALL record each purchase's `price` in USD cents as the sum of Gumroad's pre-tax `price` and `tax_cents`, and SHALL persist `tax_cents` as a non-negative integer in USD cents alongside the purchase record.

#### Scenario: Tax added on top of listed price
- **WHEN** a Gumroad webhook arrives with `price` of `1000` and `tax_cents` of `125`
- **THEN** the persisted and API-returned purchase record MUST have `price` equal to `1125` and `tax_cents` equal to `125`

#### Scenario: Tax included inside listed price
- **WHEN** a Gumroad webhook arrives with `price` of `833` and `tax_cents` of `167`
- **THEN** the persisted and API-returned purchase record MUST have `price` equal to `1000` and `tax_cents` equal to `167`

#### Scenario: Omitted or empty tax field
- **WHEN** a Gumroad webhook arrives without `tax_cents` or with an empty `tax_cents` form value and `price` of `1000`
- **THEN** the persisted and API-returned purchase record MUST default `tax_cents` to `0` and have `price` equal to `1000`

#### Scenario: Duplicate or refund webhook upsert
- **WHEN** a subsequent Gumroad webhook arrives for an existing `sale_id` (such as a retry or refund event) with `price` of `833`, `tax_cents` of `167`, and `refunded` of `true`
- **THEN** the updated purchase record MUST retain `price` equal to `1000`, `tax_cents` equal to `167`, and `refunded` equal to `true`

### Requirement: Historical purchase record tax default
Existing purchase records stored before tax tracking MUST expose a non-null `tax_cents` value of `0` without altering their previously persisted `price`.

#### Scenario: Reading a legacy purchase record after migration
- **WHEN** a purchase record created prior to tax persistence is retrieved through the purchase history endpoint
- **THEN** the response MUST include `tax_cents` equal to `0` and preserve its stored `price`

### Requirement: Tax-aware gross and net purchase aggregates
The purchase statistics endpoint SHALL compute `total_cost_cents` as the sum of tax-inclusive `price` across non-refunded matching purchases and `total_net_cost_cents` as the sum of `price - tax_cents - gumroad_fee - affiliate_credit_amount_cents` across non-refunded matching purchases, both overall and per product.

#### Scenario: Aggregate stats for taxed non-refunded purchases
- **WHEN** a user has a non-refunded purchase stored from a webhook with `price` of `833`, `tax_cents` of `167`, `gumroad_fee` of `110`, and `affiliate_credit_amount_cents` of `50`
- **THEN** purchase aggregates MUST report `total_cost_cents` of `1000` and `total_net_cost_cents` of `673` both at the top level and in that product's breakdown

#### Scenario: Refunded taxed purchases excluded from aggregates
- **WHEN** a user's taxed purchase is marked `refunded` equal to `true`
- **THEN** purchase aggregates MUST exclude that purchase from `total_purchase_count`, `total_cost_cents`, and `total_net_cost_cents`

### Requirement: Gumroad Discover fee webhook ingestion
The webhook endpoint SHALL accept Gumroad's `discover_fee_charged` boolean field (as well as `discover_fee_charge` for backwards compatibility) and expose the boolean on purchase records under `discover_fee_charge`.

#### Scenario: Webhook carries discover_fee_charged flag
- **WHEN** a Gumroad webhook arrives with `discover_fee_charged` set to `"true"`
- **THEN** the persisted and API-returned purchase record MUST have `discover_fee_charge` equal to `true`
