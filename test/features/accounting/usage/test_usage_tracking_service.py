from typing import cast
from unittest import TestCase
from uuid import UUID, uuid4

import stubs
from util.di_utils import di_for_tests

from di.di import DI
from features.accounting.usage.usage_record import UsageRecord
from features.accounting.usage.usage_tracking_service import UsageTrackingService
from features.external_tools.external_tool import ToolType
from util.config import config


class UsageTrackingServiceTest(TestCase):

    di: DI
    service: UsageTrackingService
    user_id: UUID
    payer_id: UUID

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        user = self.di.user_repo.save(stubs.domain.user())
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config())
        self.di = self.di.with_context(initiator = user, origin = chat)
        self.user_id = cast(UUID, user.id)
        self.payer_id = UUID("22222222-2222-4222-8222-b22222222222")
        self.service = self.di.usage_tracking_service
        self.addCleanup(setattr, config, "usage_maintenance_fee_credits", config.usage_maintenance_fee_credits)
        config.usage_maintenance_fee_credits = 1.0

    def test_track_text_model_with_all_tokens(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
                search_1m_tokens = 0,
                api_call = 10,
                second_of_runtime = None,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 1000,
            output_tokens = 2000,
            search_tokens = 500,
            total_tokens = 3500,
        )

        self.assertIsInstance(record, UsageRecord)
        self.assertEqual(record.user_id, self.user_id)
        self.assertEqual(record.chat_id, self.di.context.origin.chat_id)
        self.assertEqual(record.tool.id, tool.id)
        self.assertEqual(record.tool.name, tool.name)
        self.assertEqual(record.tool.provider.id, tool.provider.id)
        self.assertEqual(record.tool.provider.name, tool.provider.name)
        self.assertEqual(record.runtime_seconds, 5)
        self.assertEqual(record.input_tokens, 1000)
        self.assertEqual(record.output_tokens, 2000)
        self.assertEqual(record.search_tokens, 500)
        self.assertEqual(record.total_tokens, 3500)
        # Cost: (1000/1M * 100) + (2000/1M * 200) + (500/1M * 0) = 0.1 + 0.4 = 0.5
        self.assertAlmostEqual(record.model_cost_credits, 0.5, places = 5)
        self.assertEqual(record.api_call_cost_credits, 10.0)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(
            record.total_cost_credits,
            record.model_cost_credits + record.api_call_cost_credits + 1.0,
        )

    def test_track_text_model_with_total_tokens_only(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 3,
            payer_id = self.payer_id,
            uses_credits = False,
            total_tokens = 5000,
        )

        self.assertEqual(record.total_tokens, 5000)
        self.assertIsNone(record.input_tokens)
        self.assertIsNone(record.output_tokens)
        self.assertIsNone(record.search_tokens)
        # Cost should be 0 since no input/output tokens provided
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_text_model_calculates_total_from_components(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 500,
            output_tokens = 1000,
            total_tokens = 1500,
        )

        self.assertEqual(record.total_tokens, 1500)

    def test_track_text_model_with_search_tokens(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
                search_1m_tokens = 300,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 4,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 1000,
            output_tokens = 2000,
            search_tokens = 500,
        )

        # Cost: (1000/1M * 100) + (2000/1M * 200) + (500/1M * 300) = 0.1 + 0.4 + 0.15 = 0.65
        self.assertAlmostEqual(record.model_cost_credits, 0.65, places = 5)

    def test_track_text_model_returns_zero_model_cost_when_all_tokens_none(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
        )
        self.assertIsNotNone(record)
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_image_model_with_tokens(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
                api_call = 5,
                second_of_runtime = None,
            ),
        )
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 10,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 500,
            output_tokens = 1000,
            total_tokens = 1500,
        )

        self.assertEqual(record.input_tokens, 500)
        self.assertEqual(record.output_tokens, 1000)
        self.assertEqual(record.total_tokens, 1500)
        # Cost calculated using LLM logic: (500/1M * 100) + (1000/1M * 200) = 0.05 + 0.2 = 0.25
        self.assertAlmostEqual(record.model_cost_credits, 0.25, places = 5)
        self.assertEqual(record.api_call_cost_credits, 5.0)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(
            record.total_cost_credits,
            record.model_cost_credits + record.api_call_cost_credits + 1.0,
        )

    def test_track_image_model_with_size_1k(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 50))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["1k"],
        )

        self.assertEqual(record.output_image_sizes, ["1k"])
        self.assertEqual(record.model_cost_credits, 50.0)

    def test_track_image_model_with_size_2k(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_2k = 100))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["2k"],
        )

        self.assertEqual(record.model_cost_credits, 100.0)

    def test_track_image_model_with_size_4k(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_4k = 200))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["4k"],
        )

        self.assertEqual(record.model_cost_credits, 200.0)

    def test_track_image_model_fallback_to_1k(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 50))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["unknown"],
        )

        self.assertEqual(record.model_cost_credits, 50.0)

    def test_track_image_model_normalizes_input_size_formats(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_image_1k = 5,
                input_image_2k = 10,
                input_image_4k = 20,
            ),
        )

        variants_2k = ["2K", "2k", "2M", "2m", "2MB", "2mb", "2MP", "2mp", "2 MP", "2 mb"]
        for size_variant in variants_2k:
            record = self.service.track_image_model(
                tool = tool,
                tool_purpose = ToolType.chat,
                runtime_seconds = 1,
                payer_id = self.payer_id,
                uses_credits = False,
                input_image_sizes = [size_variant],
            )
            self.assertEqual(record.model_cost_credits, 10.0, f"Failed for variant: {size_variant}")

    def test_track_image_model_normalizes_size_formats(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                output_image_1k = 10,
                output_image_2k = 20,
                output_image_4k = 40,
            ),
        )

        # test various 2K format variants
        variants_2k = [
            "2K", "2k", "2 K", "2 k", "2M", "2m", "2 M", "2 m",
            "2MB", "2mb", "2 MB", "2 mb", "2MP", "2mp", "2 MP", "2 mp",
        ]
        for size_variant in variants_2k:
            record = self.service.track_image_model(
                tool = tool,
                tool_purpose = ToolType.chat,
                runtime_seconds = 1,
                payer_id = self.payer_id,
                uses_credits = False,
                output_image_sizes = [size_variant],
            )
            self.assertEqual(record.model_cost_credits, 20.0, f"Failed for variant: {size_variant}")

        # test 1K variants
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["1 MP"],
        )
        self.assertEqual(record.model_cost_credits, 10.0)

        # test 4K variants
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["4 MB"],
        )
        self.assertEqual(record.model_cost_credits, 40.0)

    def test_track_image_model_calculates_total_from_components(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 50))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 3,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 100,
            output_tokens = 200,
            total_tokens = 300,
            output_image_sizes = ["1k"],
        )

        self.assertEqual(record.total_tokens, 300)

    def test_track_image_model_returns_zero_model_cost_when_all_none(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
        )
        self.assertIsNotNone(record)
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_image_model_returns_zero_model_cost_when_no_pricing(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = None))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["1k"],
        )
        self.assertIsNotNone(record)
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_video_model_records_normalized_size_duration_and_cost(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                output_video_1k_second = 1,
                output_video_2k_second = 3,
                output_video_4k_second = 6,
                api_call = None,
                second_of_runtime = None,
            ),
        )

        record = self.service.track_video_model(
            tool = tool,
            tool_purpose = ToolType.videos_gen,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = True,
            output_video_size = "2K",
            output_video_duration_seconds = 5,
        )

        self.assertEqual(record.output_video_size, "2k")
        self.assertEqual(record.output_video_duration_seconds, 5)
        self.assertEqual(record.model_cost_credits, 15.0)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(record.total_cost_credits, 16.0)
        self.assertFalse(record.is_failed)

    def test_track_video_model_marks_failed_usage_record(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_video_1k_second = 2))

        record = self.service.track_video_model(
            tool = tool,
            tool_purpose = ToolType.videos_gen,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = True,
            output_video_size = "1K",
            output_video_duration_seconds = 4,
            is_failed = True,
        )

        self.assertTrue(record.is_failed)
        self.assertEqual(record.model_cost_credits, 8.0)

    def test_track_api_call(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(api_call = 10, second_of_runtime = None))
        record = self.service.track_api_call(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = False,
        )

        self.assertEqual(record.model_cost_credits, 0.0)
        self.assertEqual(record.api_call_cost_credits, 10.0)
        self.assertEqual(record.runtime_seconds, 2)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(
            record.total_cost_credits,
            record.api_call_cost_credits + 1.0,
        )

    def test_track_api_call_with_zero_cost(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(api_call = None))
        record = self.service.track_api_call(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
        )

        self.assertEqual(record.model_cost_credits, 0.0)
        self.assertEqual(record.api_call_cost_credits, 0.0)

    def test_maintenance_fee_included(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
                api_call = None,
                second_of_runtime = None,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 1000,
            total_tokens = 1000,
        )

        self.assertIsInstance(record.maintenance_fee_credits, float)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(
            record.total_cost_credits,
            record.model_cost_credits + 1.0,
        )

    def test_track_text_model_with_zero_tokens(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        # Verifies that 0 is treated as a valid value (not treated as None/missing)
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 0,
            output_tokens = 0,
            total_tokens = 0,
        )
        self.assertEqual(record.input_tokens, 0)
        self.assertEqual(record.total_tokens, 0)
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_image_model_with_zero_tokens(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        # Verifies that 0 tokens are valid for image tools too
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 0,
            output_tokens = 0,
            total_tokens = 0,
        )
        self.assertEqual(record.input_tokens, 0)
        self.assertEqual(record.total_tokens, 0)
        self.assertEqual(record.model_cost_credits, 0.0)
        self.assertEqual(record.total_tokens, 0)
        self.assertEqual(record.model_cost_credits, 0.0)

    def test_track_text_model_with_remote_runtime_cost(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(input_1m_tokens = 100, second_of_runtime = 5, api_call = None),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 1000,
            total_tokens = 1000,
            remote_runtime_seconds = 10.5,
        )
        # Runtime cost: 5 credits/second * 10.5 seconds = 52.5 credits
        self.assertAlmostEqual(record.remote_runtime_cost_credits, 52.5, places = 5)
        # Model cost: (1000/1M * 100) = 0.1
        self.assertAlmostEqual(record.model_cost_credits, 0.1, places = 5)
        # Total = model + runtime + maintenance
        self.assertAlmostEqual(
            record.total_cost_credits,
            0.1 + 52.5 + 1.0,
            places = 5,
        )

    def test_track_image_model_with_remote_runtime_cost(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(output_image_1k = 10, second_of_runtime = 3, api_call = None),
        )
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 5,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["1k"],
            remote_runtime_seconds = 8.0,
        )
        # Runtime cost: 3 credits/second * 8.0 seconds = 24.0 credits
        self.assertAlmostEqual(record.remote_runtime_cost_credits, 24.0, places = 5)
        # Model cost: 10 credits for 1k
        self.assertEqual(record.model_cost_credits, 10.0)
        # Total = model + runtime + maintenance
        self.assertAlmostEqual(
            record.total_cost_credits,
            10.0 + 24.0 + 1.0,
            places = 5,
        )

    def test_track_text_model_without_remote_runtime(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(input_1m_tokens = 100, second_of_runtime = 5, api_call = None),
        )
        # input_1m = 100 makes 1000 tokens cost 0.1 credits
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 2,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 1000,
            total_tokens = 1000,
            # remote_runtime_seconds not provided (None)
        )
        # Runtime cost should fallback to wall clock runtime_seconds (5 * 2 = 10)
        self.assertEqual(record.remote_runtime_cost_credits, 10.0)
        self.assertEqual(record.total_cost_credits, 0.1 + 10.0 + config.usage_maintenance_fee_credits)

    def test_track_text_model_persists_to_repo(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        target = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = uuid4(), external_id = "other-chat"))
        record = self.di.with_target(chat = target).usage_tracking_service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            input_tokens = 100,
            total_tokens = 100,
        )
        self.assertEqual(self.di.usage_record_repo.get_by_user(self.user_id), [record])
        self.assertEqual(record.chat_id, self.di.context.origin.chat_id)

    def test_track_image_model_persists_to_repo(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 10))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.images_gen,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
            output_image_sizes = ["1k"],
        )
        self.assertEqual(self.di.usage_record_repo.get_by_user(self.user_id), [record])

    def test_track_api_call_persists_to_repo(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(api_call = 5))
        record = self.service.track_api_call(
            tool = tool,
            tool_purpose = ToolType.api_twitter,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = False,
        )
        self.assertEqual(self.di.usage_record_repo.get_by_user(self.user_id), [record])

    def test_track_text_model_stores_payer_id_and_uses_credits(self):
        payer_id = UUID("33333333-3333-4333-8333-c33333333333")
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            input_tokens = 100,
            payer_id = payer_id,
            uses_credits = True,
        )
        self.assertEqual(record.payer_id, payer_id)
        self.assertTrue(record.uses_credits)

    def test_track_image_model_stores_payer_id_and_uses_credits(self):
        payer_id = UUID("33333333-3333-4333-8333-c33333333333")
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 10))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.images_gen,
            runtime_seconds = 1,
            output_image_sizes = ["1k"],
            payer_id = payer_id,
            uses_credits = True,
        )
        self.assertEqual(record.payer_id, payer_id)
        self.assertTrue(record.uses_credits)

    def test_track_api_call_stores_payer_id_and_uses_credits(self):
        payer_id = UUID("33333333-3333-4333-8333-c33333333333")
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(api_call = 5))
        record = self.service.track_api_call(
            tool = tool,
            tool_purpose = ToolType.api_twitter,
            runtime_seconds = 1,
            payer_id = payer_id,
            uses_credits = False,
        )
        self.assertEqual(record.payer_id, payer_id)
        self.assertFalse(record.uses_credits)

    def test_participant_details_regular_usage(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.user_id,
            uses_credits = True,
            input_tokens = 100,
        )
        self.assertIsNotNone(record.participant_details)
        self.assertIsNotNone(record.participant_details.payer)
        self.assertEqual(record.participant_details.payer.user_id, self.user_id)
        self.assertIsNotNone(record.participant_details.owner)
        self.assertEqual(record.participant_details.owner.user_id, self.user_id)
        self.assertIsNone(record.participant_details.counterpart)

    def test_participant_details_sponsored_payer_not_in_db(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = True,
            input_tokens = 100,
        )
        self.assertIsNotNone(record.participant_details)
        self.assertIsNotNone(record.participant_details.payer)
        self.assertEqual(record.participant_details.payer.user_id, self.payer_id)
        self.assertIsNone(record.participant_details.payer.full_name)
        self.assertIsNone(record.participant_details.payer.platform)
        self.assertIsNotNone(record.participant_details.owner)
        self.assertEqual(record.participant_details.owner.user_id, self.user_id)

    def test_participant_details_sponsored_payer_found_in_db(self):
        self.di.user_repo.save(stubs.domain.user(
            id = self.payer_id,
            full_name = "Payer User",
            telegram_user_id = None,
            whatsapp_user_id = None,
            connect_key = "PAYER-KEY",
        ))

        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(
                input_1m_tokens = 100,
                output_1m_tokens = 200,
            ),
        )
        record = self.service.track_text_model(
            tool = tool,
            tool_purpose = ToolType.chat,
            runtime_seconds = 1,
            payer_id = self.payer_id,
            uses_credits = True,
            input_tokens = 100,
        )

        self.assertEqual(record.participant_details.payer.user_id, self.payer_id)
        self.assertEqual(record.participant_details.payer.full_name, "Payer User")
        self.assertIsNotNone(record.participant_details.owner)
        self.assertEqual(record.participant_details.owner.user_id, self.user_id)

    def test_participant_details_image_model(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(output_image_1k = 10))
        record = self.service.track_image_model(
            tool = tool,
            tool_purpose = ToolType.images_gen,
            runtime_seconds = 1,
            payer_id = self.user_id,
            uses_credits = True,
            output_image_sizes = ["1k"],
        )
        self.assertIsNotNone(record.participant_details)
        self.assertIsNotNone(record.participant_details.payer)
        self.assertEqual(record.participant_details.payer.user_id, self.user_id)
        self.assertIsNotNone(record.participant_details.owner)
        self.assertEqual(record.participant_details.owner.user_id, self.user_id)

    def test_participant_details_api_call(self):
        tool = stubs.domain.external_tool(cost_estimate = stubs.domain.cost_estimate(api_call = 5))
        record = self.service.track_api_call(
            tool = tool,
            tool_purpose = ToolType.api_twitter,
            runtime_seconds = 1,
            payer_id = self.user_id,
            uses_credits = True,
        )
        self.assertIsNotNone(record.participant_details)
        self.assertIsNotNone(record.participant_details.payer)
        self.assertEqual(record.participant_details.payer.user_id, self.user_id)
        self.assertIsNotNone(record.participant_details.owner)
        self.assertEqual(record.participant_details.owner.user_id, self.user_id)

    def test_track_web_search_query_emits_correct_record_count(self):
        tool = stubs.domain.external_tool()
        records = self.service.track_web_search_query(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 2.0,
            payer_id = self.payer_id,
            uses_credits = False,
            query_count = 3,
        )
        self.assertEqual(len(records), 3)
        self.assertCountEqual(self.di.usage_record_repo.get_by_user(self.user_id), records)

    def test_track_web_search_query_fee_placement(self):
        tool = stubs.domain.external_tool(
            cost_estimate = stubs.domain.cost_estimate(web_search_query = 1.4),
        )
        records = self.service.track_web_search_query(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 1.0,
            payer_id = self.payer_id,
            uses_credits = False,
            query_count = 2,
        )
        for record in records:
            self.assertAlmostEqual(record.api_call_cost_credits, 1.4, places = 5)
            self.assertEqual(record.model_cost_credits, 0.0)
            self.assertEqual(record.maintenance_fee_credits, 0.0)
            self.assertAlmostEqual(record.total_cost_credits, 1.4, places = 5)

    def test_track_web_search_query_zero_count_returns_empty(self):
        tool = stubs.domain.external_tool()
        records = self.service.track_web_search_query(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 1.0,
            payer_id = self.payer_id,
            uses_credits = False,
            query_count = 0,
        )
        self.assertEqual(records, [])
        self.assertEqual(self.di.usage_record_repo.get_by_user(self.user_id), [])

    def test_track_web_search_query_payer_id_stored(self):
        tool = stubs.domain.external_tool()
        records = self.service.track_web_search_query(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 1.0,
            payer_id = self.payer_id,
            uses_credits = True,
            query_count = 1,
        )
        self.assertEqual(records[0].payer_id, self.payer_id)
        self.assertTrue(records[0].uses_credits)

    def test_track_provider_reported_cost_uses_exact_cost_as_model_cost(self):
        tool = stubs.domain.external_tool()
        record = self.service.track_provider_reported_cost(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 2.0,
            payer_id = self.payer_id,
            uses_credits = True,
            provider_cost_credits = 3.75,
            input_tokens = 10,
            output_tokens = 20,
            total_tokens = 30,
        )

        self.assertEqual(record.model_cost_credits, 3.75)
        self.assertEqual(record.api_call_cost_credits, 0.0)
        self.assertEqual(record.remote_runtime_cost_credits, 0.0)
        self.assertEqual(record.maintenance_fee_credits, 1.0)
        self.assertEqual(record.total_cost_credits, 4.75)
        self.assertEqual(record.input_tokens, 10)
        self.assertEqual(record.output_tokens, 20)
        self.assertEqual(record.total_tokens, 30)
        self.assertTrue(record.uses_credits)

    def test_track_provider_reported_cost_persists_to_repo(self):
        tool = stubs.domain.external_tool()

        record = self.service.track_provider_reported_cost(
            tool = tool,
            tool_purpose = ToolType.search,
            runtime_seconds = 1.0,
            payer_id = self.payer_id,
            uses_credits = False,
            provider_cost_credits = 1.25,
        )

        self.assertEqual(self.di.usage_record_repo.get_by_user(self.user_id), [record])
