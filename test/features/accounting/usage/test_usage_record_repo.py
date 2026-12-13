import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import stubs
from util.di_utils import di_for_tests

from db.model.usage_record import UsageRecordDB
from di.di import DI
from features.accounting.usage.usage_record import UsageRecord
from features.accounting.usage.usage_record_repo import UsageRecordRepository
from features.chat.config.chat_config import ChatConfig
from features.external_tools.external_tool import ToolType
from features.external_tools.external_tool_library import (
    CLAUDE_5_5_HAIKU,
    GPT_6_1_TERRA,
    TRANSFER_TOOL,
    WHATSAPP_MESSAGE_DELIVERY,
)
from features.users.user import User


class UsageRecordRepositoryTest(unittest.TestCase):

    di: DI
    repo: UsageRecordRepository
    user: User

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.repo = self.di.usage_record_repo
        self.user = self.di.user_repo.save(stubs.domain.user())

    def test_create(self):
        record = stubs.domain.usage_record(
            user_id = self.user.id,
            payer_id = self.user.id,
            tool = GPT_6_1_TERRA,
            tool_purpose = ToolType.vision,
            model_cost_credits = 0.5,
            remote_runtime_cost_credits = 0.1,
            api_call_cost_credits = 0.0,
            maintenance_fee_credits = 0.1,
            total_cost_credits = 0.7,
            output_image_sizes = ["1024x1024"],
            output_video_size = "1k",
            output_video_duration_seconds = 5,
        )

        persisted = self.repo.create(record)

        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.user_id, self.user.id)
        self.assertEqual(persisted.tool.id, record.tool.id)
        self.assertEqual(persisted.tool_purpose, ToolType.vision)
        self.assertEqual(persisted.total_cost_credits, 0.7)
        self.assertEqual(persisted.output_image_sizes, ["1024x1024"])
        self.assertEqual(persisted.output_video_size, "1k")
        self.assertEqual(persisted.output_video_duration_seconds, 5)

    def test_create_defers_commit_when_requested(self):
        record = stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id)

        self.repo.create(record, commit = False)

        self.di.db.rollback()
        self.assertEqual(len(self.repo.get_by_user(self.user.id)), 0)

    def test_create_deferred_commit_persists_with_caller_commit(self):
        record = stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id)

        self.repo.create(record, commit = False)
        self.di.db.commit()

        self.assertEqual(len(self.repo.get_by_user(self.user.id)), 1)

    def test_get(self):
        record = stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id)
        self.repo.create(record)

        db_record = (
            self.di.db
            .query(UsageRecordDB)
            .filter(
                UsageRecordDB.user_id == self.user.id,
            )
            .first()
        )

        fetched = self.repo.get(db_record.id)

        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.user_id, self.user.id)
        self.assertEqual(fetched.tool.id, record.tool.id)

    def test_get_nonexistent(self):
        fetched = self.repo.get(uuid4())
        self.assertIsNone(fetched)

    def test_get_by_user_pagination_limit(self):
        for _ in range(3):
            self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id))

        records = self.repo.get_by_user(self.user.id, limit = 2)
        self.assertEqual(len(records), 2)

        records_all = self.repo.get_by_user(self.user.id, limit = 10)
        self.assertEqual(len(records_all), 3)

    def test_get_by_user_pagination_skip(self):
        for _ in range(5):
            self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id))

        records = self.repo.get_by_user(self.user.id, skip = 2, limit = 10)
        self.assertEqual(len(records), 3)

    def test_get_by_user_start_date_filter(self):
        now = datetime.now(timezone.utc)
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now - timedelta(days = 2),
            ),
        )
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, timestamp = now))

        records = self.repo.get_by_user(self.user.id, start_date = now - timedelta(hours = 1))

        self.assertEqual(len(records), 1)

    def test_get_by_user_end_date_filter(self):
        now = datetime.now(timezone.utc)
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now - timedelta(days = 2),
            ),
        )
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, timestamp = now))

        records = self.repo.get_by_user(self.user.id, end_date = now - timedelta(days = 1))

        self.assertEqual(len(records), 1)

    def test_get_by_user_date_range_filter(self):
        now = datetime.now(timezone.utc)
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now - timedelta(days = 5),
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now - timedelta(days = 2),
            ),
        )
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, timestamp = now))

        records = self.repo.get_by_user(
            self.user.id,
            start_date = now - timedelta(days = 3),
            end_date = now - timedelta(days = 1),
        )

        self.assertEqual(len(records), 1)

    def test_get_by_user_include_sponsored(self):
        sponsored_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-sponsored",
                connect_key = "SPONSORED-KEY",
            ),
        )

        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = sponsored_user.id,
                payer_id = self.user.id,
                total_cost_credits = 20,
            ),
        )

        records = self.repo.get_by_user(self.user.id, include_sponsored = True)

        self.assertEqual(len(records), 2)

    def test_get_by_user_exclude_self(self):
        sponsored_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-sponsored",
                connect_key = "SPONSORED-KEY",
            ),
        )

        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = sponsored_user.id,
                payer_id = self.user.id,
                total_cost_credits = 20,
            ),
        )

        records = self.repo.get_by_user(self.user.id, include_sponsored = True, exclude_self = True)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].user_id, sponsored_user.id)

    def test_get_aggregates_by_user(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
                runtime_seconds = 1.0,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 5,
                runtime_seconds = 1.0,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = CLAUDE_5_5_HAIKU,
                tool_purpose = ToolType.images_gen,
                total_cost_credits = 20,
                runtime_seconds = 1.0,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id)

        self.assertEqual(stats.total_records, 3)
        self.assertEqual(stats.total_cost_credits, 35.0)
        self.assertEqual(stats.total_runtime_seconds, 3.0)

        # by_tool (keyed by tool_id)
        self.assertEqual(len(stats.by_tool), 2)
        self.assertEqual(stats.by_tool[GPT_6_1_TERRA.id].record_count, 2)
        self.assertEqual(stats.by_tool[GPT_6_1_TERRA.id].total_cost, 15.0)
        self.assertEqual(stats.by_tool[CLAUDE_5_5_HAIKU.id].record_count, 1)
        self.assertEqual(stats.by_tool[CLAUDE_5_5_HAIKU.id].total_cost, 20.0)

        # by_purpose
        self.assertEqual(len(stats.by_purpose), 2)
        self.assertEqual(stats.by_purpose[ToolType.chat.value].record_count, 2)
        self.assertEqual(stats.by_purpose[ToolType.chat.value].total_cost, 15.0)
        self.assertEqual(stats.by_purpose[ToolType.images_gen.value].record_count, 1)
        self.assertEqual(stats.by_purpose[ToolType.images_gen.value].total_cost, 20.0)

        # by_provider (keyed by provider_id)
        self.assertEqual(len(stats.by_provider), 2)
        self.assertEqual(stats.by_provider[GPT_6_1_TERRA.provider.id].record_count, 2)
        self.assertEqual(stats.by_provider[GPT_6_1_TERRA.provider.id].total_cost, 15.0)
        self.assertEqual(stats.by_provider[CLAUDE_5_5_HAIKU.provider.id].record_count, 1)
        self.assertEqual(stats.by_provider[CLAUDE_5_5_HAIKU.provider.id].total_cost, 20.0)

        # all_tools_used (list of ToolInfo)
        tool_ids = [t.id for t in stats.all_tools_used]
        self.assertIn(GPT_6_1_TERRA.id, tool_ids)
        self.assertIn(CLAUDE_5_5_HAIKU.id, tool_ids)
        self.assertIn(ToolType.chat.value, stats.all_purposes_used)
        self.assertIn(ToolType.images_gen.value, stats.all_purposes_used)

    def test_get_aggregates_by_user_empty(self):
        stats = self.repo.get_aggregates_by_user(self.user.id)

        self.assertEqual(stats.total_records, 0)
        self.assertEqual(stats.total_cost_credits, 0.0)
        self.assertEqual(stats.total_runtime_seconds, 0.0)
        self.assertEqual(len(stats.by_tool), 0)
        self.assertEqual(len(stats.by_purpose), 0)
        self.assertEqual(len(stats.by_provider), 0)
        self.assertEqual(len(stats.all_tools_used), 0)
        self.assertEqual(len(stats.all_purposes_used), 0)
        self.assertEqual(len(stats.all_providers_used), 0)

    def test_get_aggregates_by_user_with_date_filter(self):
        now = datetime.now(timezone.utc)
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now - timedelta(days = 5),
                total_cost_credits = 100,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = now,
                total_cost_credits = 10,
            ),
        )

        stats = self.repo.get_aggregates_by_user(
            self.user.id,
            start_date = now - timedelta(hours = 1),
        )

        self.assertEqual(stats.total_records, 1)
        self.assertEqual(stats.total_cost_credits, 10.0)

    def test_get_aggregates_by_user_include_sponsored(self):
        sponsored_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-sponsored",
                connect_key = "SPONSORED-KEY",
            ),
        )

        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = sponsored_user.id,
                payer_id = self.user.id,
                total_cost_credits = 20,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id, include_sponsored = True)

        self.assertEqual(stats.total_records, 2)
        self.assertEqual(stats.total_cost_credits, 30.0)

    def test_get_by_user_tool_filter(self):
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, tool = GPT_6_1_TERRA))
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, tool = GPT_6_1_TERRA))
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = CLAUDE_5_5_HAIKU,
            ),
        )

        records = self.repo.get_by_user(self.user.id, tool_id = GPT_6_1_TERRA.id)

        self.assertEqual(len(records), 2)
        for r in records:
            self.assertEqual(r.tool.id, GPT_6_1_TERRA.id)

    def test_get_by_user_purpose_filter(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool_purpose = ToolType.images_gen,
            ),
        )

        records = self.repo.get_by_user(self.user.id, purpose = ToolType.chat.value)

        self.assertEqual(len(records), 2)
        for r in records:
            self.assertEqual(r.tool_purpose, ToolType.chat)

    def test_get_by_user_provider_filter(self):
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, tool = GPT_6_1_TERRA))
        self.repo.create(stubs.domain.usage_record(user_id = self.user.id, payer_id = self.user.id, tool = GPT_6_1_TERRA))
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = CLAUDE_5_5_HAIKU,
            ),
        )

        records = self.repo.get_by_user(self.user.id, provider_id = GPT_6_1_TERRA.provider.id)

        self.assertEqual(len(records), 2)
        for r in records:
            self.assertEqual(r.tool.provider.id, GPT_6_1_TERRA.provider.id)

    def test_get_aggregates_by_user_with_filter_keeps_all_lists_unfiltered(self):
        # Create records with different tools
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = CLAUDE_5_5_HAIKU,
                tool_purpose = ToolType.images_gen,
                total_cost_credits = 20,
            ),
        )

        # Filter by GPT_6_1_TERRA only
        stats = self.repo.get_aggregates_by_user(self.user.id, tool_id = GPT_6_1_TERRA.id)

        # Totals should be filtered (only GPT_6_1_TERRA)
        self.assertEqual(stats.total_records, 1)
        self.assertEqual(stats.total_cost_credits, 10.0)
        self.assertEqual(len(stats.by_tool), 1)
        self.assertIn(GPT_6_1_TERRA.id, stats.by_tool)

        # But all_*_used lists should include ALL tools in the date range (unfiltered)
        tool_ids = [t.id for t in stats.all_tools_used]
        self.assertEqual(len(tool_ids), 2)
        self.assertIn(GPT_6_1_TERRA.id, tool_ids)
        self.assertIn(CLAUDE_5_5_HAIKU.id, tool_ids)

        # Same for purposes
        self.assertEqual(len(stats.all_purposes_used), 2)
        self.assertIn(ToolType.chat.value, stats.all_purposes_used)
        self.assertIn(ToolType.images_gen.value, stats.all_purposes_used)

        # Same for providers
        provider_ids = [p.id for p in stats.all_providers_used]
        self.assertEqual(len(provider_ids), 2)
        self.assertIn(GPT_6_1_TERRA.provider.id, provider_ids)
        self.assertIn(CLAUDE_5_5_HAIKU.provider.id, provider_ids)

    def test_get_by_user_includes_transfers_by_default(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
            ),
        )

        records = self.repo.get_by_user(self.user.id)

        self.assertEqual(len(records), 2)

    def test_get_by_user_exclude_transfers(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
            ),
        )

        records = self.repo.get_by_user(self.user.id, include_transfers = False)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].tool_purpose, ToolType.chat)

    def test_get_by_user_only_transfers(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
            ),
        )

        records = self.repo.get_by_user(self.user.id, only_transfers = True)

        self.assertEqual(len(records), 2)
        for r in records:
            self.assertEqual(r.tool_purpose, ToolType.credit_transfer)

    def test_get_aggregates_includes_transfers_by_default(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 50,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id)

        self.assertEqual(stats.total_records, 2)
        self.assertEqual(stats.total_cost_credits, 60.0)
        self.assertIn(ToolType.credit_transfer.value, stats.all_purposes_used)

    def test_get_aggregates_exclude_transfers(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 50,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id, include_transfers = False)

        self.assertEqual(stats.total_records, 1)
        self.assertEqual(stats.total_cost_credits, 10.0)
        self.assertNotIn(ToolType.credit_transfer.value, stats.all_purposes_used)

    def test_get_aggregates_only_transfers(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 50,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id, only_transfers = True)

        self.assertEqual(stats.total_records, 1)
        self.assertEqual(stats.total_cost_credits, 50.0)
        self.assertNotIn(ToolType.chat.value, stats.all_purposes_used)

    def test_get_by_user_includes_incoming_transfer_as_counterpart(self):
        other_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-other",
                connect_key = "OTHER-KEY",
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = other_user.id,
                payer_id = other_user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 25,
                counterpart_id = self.user.id,
            ),
        )

        records = self.repo.get_by_user(self.user.id)

        self.assertEqual(len(records), 2)
        purposes = {r.tool_purpose for r in records}
        self.assertIn(ToolType.credit_transfer, purposes)
        self.assertIn(ToolType.chat, purposes)

    def test_get_by_user_excludes_incoming_transfer_when_transfers_excluded(self):
        other_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-other",
                connect_key = "OTHER-KEY",
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = other_user.id,
                payer_id = other_user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 25,
                counterpart_id = self.user.id,
            ),
        )

        records = self.repo.get_by_user(self.user.id, include_transfers = False)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].tool_purpose, ToolType.chat)

    def test_get_by_user_only_transfers_includes_counterpart(self):
        other_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-other",
                connect_key = "OTHER-KEY",
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = other_user.id,
                payer_id = other_user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 25,
                counterpart_id = self.user.id,
            ),
        )

        records = self.repo.get_by_user(self.user.id, only_transfers = True)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].tool_purpose, ToolType.credit_transfer)
        self.assertEqual(records[0].counterpart_id, self.user.id)

    def test_get_aggregates_includes_incoming_transfer_as_counterpart(self):
        other_user = self.di.user_repo.save(
            stubs.domain.user(
                id = uuid4(),
                telegram_user_id = 987654321,
                whatsapp_user_id = "whatsapp-other",
                connect_key = "OTHER-KEY",
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                tool = GPT_6_1_TERRA,
                total_cost_credits = 10,
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = other_user.id,
                payer_id = other_user.id,
                tool = TRANSFER_TOOL,
                tool_purpose = ToolType.credit_transfer,
                total_cost_credits = 25,
                counterpart_id = self.user.id,
            ),
        )

        stats = self.repo.get_aggregates_by_user(self.user.id)

        self.assertEqual(stats.total_records, 2)
        self.assertEqual(stats.total_cost_credits, 35.0)

    def test_delete_older_than(self):
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = datetime.now(timezone.utc) - timedelta(days = 31),
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = datetime.now(timezone.utc) - timedelta(days = 31),
            ),
        )
        self.repo.create(
            stubs.domain.usage_record(
                user_id = self.user.id,
                payer_id = self.user.id,
                timestamp = datetime.now(timezone.utc),
            ),
        )
        cutoff = datetime.now(timezone.utc) - timedelta(days = 30)

        deleted_count = self.repo.delete_older_than(cutoff)

        self.assertEqual(deleted_count, 2)
        remaining = self.repo.get_by_user(self.user.id)
        self.assertEqual(len(remaining), 1)


class UsageRecordReconciliationTest(unittest.TestCase):

    di: DI
    repo: UsageRecordRepository
    user: User
    recipient: User
    chat: ChatConfig
    record: UsageRecord

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.repo = self.di.usage_record_repo
        self.user = self.di.user_repo.save(stubs.domain.user())
        self.recipient = self.di.user_repo.save(stubs.domain.user(
            id = uuid4(),
            telegram_user_id = None,
            whatsapp_user_id = None,
            connect_key = "DELIVERY-RECIPIENT",
        ))
        self.chat = self.di.chat_config_repo.save(stubs.domain.chat_config())
        self.record = stubs.domain.usage_record(
            user_id = self.user.id,
            payer_id = self.user.id,
            chat_id = self.chat.chat_id,
            counterpart_id = self.recipient.id,
            tool = WHATSAPP_MESSAGE_DELIVERY,
            tool_purpose = ToolType.message_delivery,
            model_cost_credits = 0.5,
            remote_runtime_cost_credits = 0.3,
            api_call_cost_credits = 0.4,
            maintenance_fee_credits = 0.2,
            total_cost_credits = 1.4,
        )

    def test_reconcile_lower_api_cost_preserves_other_costs_and_commits(self):
        self.repo.create(self.record)

        delta = self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id)

        self.assertAlmostEqual(delta, -0.4)
        with self.di.new_session() as db:
            repo = self.di.with_session(db).usage_record_repo
            updated = repo.get_by_user(self.user.id)[0]
            self.assertEqual(updated.api_call_cost_credits, 0.0)
            self.assertAlmostEqual(updated.total_cost_credits, 1.0)
            self.assertEqual(updated.model_cost_credits, 0.5)
            self.assertEqual(updated.remote_runtime_cost_credits, 0.3)
            self.assertEqual(updated.maintenance_fee_credits, 0.2)
            self.assertIsNone(repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_reconcile_higher_api_cost_increases_total_by_only_the_difference(self):
        self.repo.create(self.record)

        delta = self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.6, self.recipient.id)

        self.assertAlmostEqual(delta, 0.2)
        updated = self.repo.get_by_user(self.user.id)[0]
        self.assertEqual(updated.api_call_cost_credits, 0.6)
        self.assertAlmostEqual(updated.total_cost_credits, 1.6)
        self.assertEqual(updated.model_cost_credits, 0.5)
        self.assertEqual(updated.remote_runtime_cost_credits, 0.3)
        self.assertEqual(updated.maintenance_fee_credits, 0.2)

    def test_matching_api_cost_is_still_marked_reconciled(self):
        self.repo.create(self.record)

        delta = self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.4, self.recipient.id)

        self.assertEqual(delta, 0.0)
        updated = self.repo.get_by_user(self.user.id)[0]
        self.assertEqual(updated.api_call_cost_credits, 0.4)
        self.assertEqual(updated.total_cost_credits, 1.4)
        self.assertIsNone(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_mark_reconciled_preserves_costs_and_consumes_pending_record(self):
        self.repo.create(self.record)

        self.repo.mark_latest_delivery_reconciled(self.chat.chat_id, self.recipient.id)

        with self.di.new_session() as db:
            repo = self.di.with_session(db).usage_record_repo
            updated = repo.get_by_user(self.user.id)[0]
            self.assertEqual(updated.api_call_cost_credits, 0.4)
            self.assertEqual(updated.total_cost_credits, 1.4)
            self.assertEqual(updated.model_cost_credits, 0.5)
            self.assertEqual(updated.remote_runtime_cost_credits, 0.3)
            self.assertEqual(updated.maintenance_fee_credits, 0.2)
            self.assertTrue(updated.is_delivery_reconciled)
            self.assertIsNone(repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_reconcile_latest_then_the_next_unreconciled_record(self):
        self.repo.create_all([
            replace(self.record, timestamp = self.record.timestamp - timedelta(seconds = 1)),
            self.record,
        ])

        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.8, self.recipient.id), 0.4)
        records = self.repo.get_by_user(self.user.id)
        self.assertEqual([record.api_call_cost_credits for record in records], [0.8, 0.4])
        self.assertAlmostEqual(records[0].total_cost_credits, 1.8)
        self.assertEqual(records[1].total_cost_credits, 1.4)

        self.assertEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.4, self.recipient.id), 0.0)
        self.assertIsNone(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_reconcile_does_not_consume_other_chats_purposes_or_recipients(self):
        other_chat = self.di.chat_config_repo.save(stubs.domain.chat_config(
            chat_id = uuid4(), external_id = "other-chat",
        ))
        other_recipient = self.di.user_repo.save(stubs.domain.user(
            id = uuid4(),
            telegram_user_id = None,
            whatsapp_user_id = None,
            connect_key = "OTHER-DELIVERY-RECIPIENT",
        ))
        self.repo.create_all([
            self.record,
            replace(self.record, tool_purpose = ToolType.vision, timestamp = self.record.timestamp + timedelta(seconds = 1)),
            replace(self.record, chat_id = other_chat.chat_id, timestamp = self.record.timestamp + timedelta(seconds = 2)),
            replace(self.record, counterpart_id = other_recipient.id, timestamp = self.record.timestamp + timedelta(seconds = 3)),
        ])

        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id), -0.4)
        self.assertIsNone(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))
        records = self.repo.get_by_user(self.user.id)
        self.assertEqual([record.api_call_cost_credits for record in records], [0.4, 0.4, 0.4, 0.0])
        self.assertEqual(self.repo.reconcile_latest_delivery(other_chat.chat_id, 0.4, self.recipient.id), 0.0)
        self.assertEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.4, other_recipient.id), 0.0)

    def test_reconcile_without_pending_records_returns_none(self):
        self.assertIsNone(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_deferred_reconciliation_rolls_back_costs_and_flag(self):
        self.repo.create(self.record)

        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id, commit = False), -0.4)  # ruff: ignore[line-too-long]
        self.di.db.rollback()

        unchanged = self.repo.get_by_user(self.user.id)[0]
        self.assertEqual(unchanged.api_call_cost_credits, 0.4)
        self.assertEqual(unchanged.total_cost_credits, 1.4)
        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id), -0.4)

    def test_deferred_reconciliation_persists_with_caller_commit(self):
        self.repo.create(self.record)

        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id, commit = False), -0.4)  # ruff: ignore[line-too-long]
        self.di.db.commit()

        with self.di.new_session() as db:
            repo = self.di.with_session(db).usage_record_repo
            updated = repo.get_by_user(self.user.id)[0]
            self.assertEqual(updated.api_call_cost_credits, 0.0)
            self.assertAlmostEqual(updated.total_cost_credits, 1.0)
            self.assertIsNone(repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))

    def test_reconcile_skips_a_newer_already_reconciled_record(self):
        self.repo.create_all([
            self.record,
            replace(
                self.record,
                timestamp = self.record.timestamp + timedelta(seconds = 1),
                api_call_cost_credits = 0.9,
                total_cost_credits = 1.9,
                is_delivery_reconciled = True,
            ),
        ])

        self.assertAlmostEqual(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id), -0.4)

        records = self.repo.get_by_user(self.user.id)
        self.assertEqual(records[0].api_call_cost_credits, 0.9)
        self.assertEqual(records[0].total_cost_credits, 1.9)
        self.assertTrue(records[0].is_delivery_reconciled)
        self.assertEqual(records[1].api_call_cost_credits, 0.0)
        self.assertAlmostEqual(records[1].total_cost_credits, 1.0)
        self.assertTrue(records[1].is_delivery_reconciled)
        self.assertIsNone(self.repo.reconcile_latest_delivery(self.chat.chat_id, 0.0, self.recipient.id))
