import unittest

import stubs
from pydantic import ValidationError

from api.model.gumroad_ping_payload import GumroadPingPayload


class GumroadPingPayloadTest(unittest.TestCase):

    def test_coerces_form_string_booleans_and_integers(self):
        raw = stubs.api.gumroad_ping_payload().model_dump() | {
            "price": "833",
            "tax_cents": "167",
            "quantity": "2",
            "gumroad_fee": "110",
            "affiliate_credit_amount_cents": "50",
            "test": "TRUE",
            "is_preorder_authorization": "false",
            "refunded": "true",
        }

        payload = GumroadPingPayload.model_validate(raw)

        self.assertEqual(payload.price, 833)
        self.assertEqual(payload.tax_cents, 167)
        self.assertEqual(payload.quantity, 2)
        self.assertEqual(payload.gumroad_fee, 110)
        self.assertEqual(payload.affiliate_credit_amount_cents, 50)
        self.assertTrue(payload.test)
        self.assertFalse(payload.is_preorder_authorization)
        self.assertTrue(payload.refunded)

    def test_coerces_empty_and_none_optional_cent_fields_to_zero(self):
        base = stubs.api.gumroad_ping_payload().model_dump()

        for empty_value in ("", None):
            with self.subTest(empty_value = empty_value):
                raw = base | {
                    "tax_cents": empty_value,
                    "gumroad_fee": empty_value,
                    "affiliate_credit_amount_cents": empty_value,
                }
                payload = GumroadPingPayload.model_validate(raw)
                self.assertEqual(payload.tax_cents, 0)
                self.assertEqual(payload.gumroad_fee, 0)
                self.assertEqual(payload.affiliate_credit_amount_cents, 0)

        omitted = dict(base)
        omitted.pop("tax_cents")
        payload = GumroadPingPayload.model_validate(omitted)
        self.assertEqual(payload.tax_cents, 0)

    def test_rejects_empty_required_int_fields(self):
        base = stubs.api.gumroad_ping_payload().model_dump()

        for field in ("price", "quantity"):
            with self.subTest(field = field), self.assertRaises(ValidationError):
                GumroadPingPayload.model_validate(base | {field: ""})

    def test_accepts_discover_fee_charged_and_legacy_alias(self):
        base = stubs.api.gumroad_ping_payload().model_dump()
        base.pop("discover_fee_charge")

        from_gumroad = GumroadPingPayload.model_validate(base | {"discover_fee_charged": "true"})
        self.assertTrue(from_gumroad.discover_fee_charge)

        from_legacy = GumroadPingPayload.model_validate(base | {"discover_fee_charge": "true"})
        self.assertTrue(from_legacy.discover_fee_charge)

        omitted = GumroadPingPayload.model_validate(base)
        self.assertFalse(omitted.discover_fee_charge)
