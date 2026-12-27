import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from threading import Event
from typing import cast
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fakes.fake_chat_model import FakeChatModel
from fakes.fake_telegram_bot_api import FakeTelegramBotAPI
from fakes.fake_url_shortener import FakeUrlShortener
from fakes.fake_whatsapp_bot_api import FakeWhatsAppBotAPI
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import event
from stubs import domain, external
from util.di_utils import di_for_tests

from db.model.chat_config import ChatConfigDB
from db.model.chat_message_burst import ChatMessageBurstDB
from di.di import DI
from features.chat import message_burst_service
from features.chat.ingested_chat_message import IngestedChatMessage
from features.chat.message_burst_service import MessageBurstService
from features.external_tools.external_tool import ToolType
from features.integrations.integrations import resolve_agent_user, resolve_external_handle
from util.config import config


class MessageBurstServiceTest(TestCase):

    di: DI
    service: MessageBurstService
    model: FakeChatModel
    telegram: FakeTelegramBotAPI
    whatsapp: FakeWhatsAppBotAPI
    ingested: IngestedChatMessage

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        author = self.di.user_repo.save(domain.user())
        chat = self.di.chat_config_repo.save(domain.chat_config(is_private = True, external_id = "123"))
        self.di.chat_membership_repo.save(domain.chat_membership(user_id = author.id, chat_id = chat.chat_id))
        self.di = self.di.with_context(initiator = author, origin = chat)
        message = self.di.chat_message_repo.save(domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "message-1",
            sent_at = datetime(2026, 1, 2, 12),
            text = "hello",
            ingestion_order = 1,
        ))
        self.ingested = domain.ingested_chat_message(chat = chat, author = author, message = message, raw_message_text = "hello")
        self.model = cast(FakeChatModel, self.di.base_chat_langchain_model(domain.configured_tool()))
        self.telegram = cast(FakeTelegramBotAPI, self.di.telegram_bot_api)
        self.whatsapp = cast(FakeWhatsAppBotAPI, self.di.whatsapp_bot_api)
        self.service = self.di.message_burst_service

    def __prepare_whatsapp_message(self, raw_message_text: str, credit_balance: float = 0.0) -> IngestedChatMessage:
        author = self.di.user_repo.save(replace(
            self.ingested.author,
            credit_balance = credit_balance,
            whatsapp_user_id = "15551234567",
        ))
        chat = self.di.chat_config_repo.save(replace(
            self.ingested.chat,
            chat_type = ChatConfigDB.ChatType.whatsapp,
            external_id = author.whatsapp_user_id,
        ))
        message = self.di.chat_message_repo.save(replace(
            self.ingested.message,
            text = raw_message_text,
            sent_at = datetime.now(),
        ))
        self.di = self.di.with_context(initiator = author, origin = chat)
        self.service = self.di.message_burst_service
        cast(FakeUrlShortener, self.di.url_shortener("https://example.com/settings")).short_url = (
            "https://example.com/settings?token=abc123"
        )
        self.ingested = replace(
            self.ingested,
            author = author,
            chat = chat,
            message = message,
            raw_message_text = raw_message_text,
        )
        return self.ingested

    def __save_prior_message(self, message_id: str, text: str, sent_at: datetime) -> None:
        self.di.chat_message_repo.save(domain.chat_message(
            chat_id = self.ingested.chat.chat_id,
            author_id = self.ingested.author.id,
            message_id = message_id,
            sent_at = sent_at,
            text = text,
            ingestion_order = None,
        ))

    def test_explicit_address_ignores_quoted_mentions(self):
        chat_type = ChatConfigDB.ChatType.telegram
        handle = resolve_external_handle(resolve_agent_user(chat_type), chat_type)

        self.assertTrue(self.service.is_explicitly_addressed(f"hello @{handle}", chat_type))
        self.assertFalse(self.service.is_explicitly_addressed(f">> hello @{handle}\nnot addressed", chat_type))

    def test_claimed_message_uses_cutoff_and_aggregate_addressing(self):
        self.ingested.chat.is_private = False
        self.ingested.chat.reply_chance_percent = 0
        self.di.chat_membership_repo.save(domain.chat_membership(
            user_id = self.ingested.author.id,
            chat_id = self.ingested.chat.chat_id,
            split_messages = False,
        ))
        other_member = self.di.user_repo.save(replace(
            self.ingested.author,
            id = uuid4(),
            telegram_user_id = 987654321,
            whatsapp_user_id = "other-member",
            connect_key = "OTHER-MEMBER",
        ))
        self.di.chat_membership_repo.save(domain.chat_membership(
            user_id = other_member.id,
            chat_id = self.ingested.chat.chat_id,
            split_messages = True,
        ))
        self.di.chat_message_repo.save(domain.chat_message(
            chat_id = self.ingested.chat.chat_id,
            author_id = self.ingested.author.id,
            message_id = "newer",
            ingestion_order = 2,
            sent_at = self.ingested.message.sent_at + timedelta(seconds = 1),
            text = "Future message outside this burst",
        ))
        claim = domain.claimed_chat_message_burst(
            chat_id = self.ingested.chat.chat_id,
            author_id = self.ingested.author.id,
            last_message_sent_at = self.ingested.message.sent_at,
            last_message_ingestion_order = self.ingested.message.ingestion_order,
            is_addressed = True,
        )
        content = "First paragraph\n\nSecond paragraph\n\nThird paragraph"
        self.model.responses.append(external.ai_message(content = content))

        result = self.service.process_message(self.ingested, claim = claim)

        self.assertTrue(result)
        self.assertEqual(
            [message["text"] for message in self.telegram.get_sent_messages("123")],
            [content],
        )
        self.assertNotIn("Future message outside this burst", str(self.model.prompts))
        self.assertIn("hello", str(self.model.prompts))

    def test_delivery_failure_sends_separate_error_notification(self):
        self.di.chat_membership_repo.save(domain.chat_membership(
            user_id = self.ingested.author.id,
            chat_id = self.ingested.chat.chat_id,
            split_messages = False,
        ))
        self.model.responses.append(external.ai_message(content = "Undelivered response"))
        self.telegram.delivery_errors_once["123"] = OSError("Delivery failed\n\nRetry later")

        self.assertFalse(self.service.process_message(self.ingested))

        sent_texts = [message["text"] for message in self.telegram.get_sent_messages("123")]
        self.assertNotIn("Undelivered response", sent_texts)
        self.assertEqual(len(sent_texts), 1)
        self.assertIn("```\nDelivery failed\n\nRetry later\n```", sent_texts[0])

    def test_reaction_response_is_stored_and_sent(self):
        self.model.responses.append(external.ai_message(content = "👍"))

        self.assertTrue(self.service.process_message(self.ingested))

        self.assertEqual(self.telegram.reactions[("123", "message-1")], "👍")
        saved = self.di.chat_message_repo.get(self.ingested.chat.chat_id, "reaction:message-1")
        self.assertEqual(saved.text, "<reaction>👍</reaction>")

    def test_failed_funded_response_sends_one_error_message_then_reacts(self):
        message = self.__prepare_whatsapp_message("hello", credit_balance = 0.4)
        self.model.responses.append(OSError("Test error"))

        self.assertTrue(self.service.process_message(message))

        sent_messages = self.whatsapp.get_sent_messages(str(message.chat.external_id))
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("Test error", sent_messages[0]["text"])
        self.assertIn("Use /settings", sent_messages[0]["text"])
        self.assertEqual(
            self.whatsapp.reactions[(str(message.chat.external_id), message.message.message_id)],
            "👎",
        )
        self.assertAlmostEqual(self.di.user_repo.get(message.author.id).credit_balance, 0.0)

    def test_whatsapp_message_marks_final_message_read(self):
        self.ingested.chat.chat_type = ChatConfigDB.ChatType.whatsapp
        initial_balance = self.ingested.author.credit_balance
        price = self.di.messaging_price_service.get(self.ingested.chat.chat_type, self.ingested.author.whatsapp_user_id or "")
        self.model.responses.append(external.ai_message(content = "First paragraph\n\nSecond paragraph\n\nThird paragraph"))

        self.assertTrue(self.service.process_message(self.ingested))

        self.assertEqual(
            [message["text"] for message in self.whatsapp.get_sent_messages("123")],
            ["First paragraph", "Second paragraph", "Third paragraph"],
        )
        records = [
            record
            for record in self.di.usage_record_repo.get_by_user(self.ingested.author.id)
            if record.tool_purpose == ToolType.message_delivery
        ]
        self.assertEqual(len(records), 3)
        self.assertEqual([record.api_call_cost_credits for record in records], [price] * 3)
        self.assertAlmostEqual(self.di.user_repo.get(self.ingested.author.id).credit_balance, initial_balance - 3 * price)
        self.assertIn("message-1", self.whatsapp.read_messages)

    def test_whatsapp_read_receipt_failure_does_not_fail_delivered_response(self):
        self.ingested.chat.chat_type = ChatConfigDB.ChatType.whatsapp
        content = "First paragraph\n\nSecond paragraph\n\nThird paragraph"

        def respond_after_membership_removal() -> BaseMessage:
            self.di.chat_membership_repo.delete(self.ingested.author.id, self.ingested.chat.chat_id)
            return external.ai_message(content = content)

        self.model.responses.append(respond_after_membership_removal)

        with patch.object(self.whatsapp, "mark_as_read", side_effect = OSError("Read receipt failed")):
            self.assertTrue(self.service.process_message(self.ingested))

        self.assertEqual([message["text"] for message in self.whatsapp.get_sent_messages("123")], [content])
        self.assertIsNone(self.di.chat_membership_repo.get(self.ingested.author.id, self.ingested.chat.chat_id))

    def test_delayed_attempt_replies_only_after_sleep_finishes(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        scheduled = self.service.record(self.ingested.message, is_addressed = True)
        self.model.responses.append(external.ai_message(content = "Delayed reply"))

        async def scenario():
            sleep_started = asyncio.Event()
            release_sleep = asyncio.Event()

            async def suspended_sleep(delay_s: float):
                sleep_started.set()
                await release_sleep.wait()

            # control the system timer; application processing and delivery remain real
            with patch("asyncio.sleep", new = suspended_sleep):
                task = asyncio.create_task(self.service.process_after_quiet_period(scheduled))
                try:
                    await asyncio.wait_for(sleep_started.wait(), timeout = 5)
                    self.assertFalse(task.done())
                    self.assertEqual(self.telegram.get_sent_messages("123"), [])
                finally:
                    release_sleep.set()
                    result = await asyncio.wait_for(task, timeout = 5)
                self.assertTrue(result)

        asyncio.run(scenario())
        self.assertEqual([message["text"] for message in self.telegram.get_sent_messages("123")], ["Delayed reply"])

    def test_unfunded_non_command_reacts_without_sending(self):
        message = self.__prepare_whatsapp_message("hello")

        self.assertFalse(self.service.process_message(message))

        self.assertEqual(self.whatsapp.get_sent_messages(str(message.chat.external_id)), [])
        self.assertEqual(
            self.whatsapp.reactions[(str(message.chat.external_id), message.message.message_id)],
            "👎",
        )
        self.assertEqual(self.model.prompts, [])

    def test_first_unfunded_command_charges_initiator_into_overdraft(self):
        message = self.__prepare_whatsapp_message("/settings")

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(len(self.whatsapp.get_sent_messages(str(message.chat.external_id))), 1)
        self.assertAlmostEqual(self.di.user_repo.get(message.author.id).credit_balance, -0.4)
        self.assertNotIn((str(message.chat.external_id), message.message.message_id), self.whatsapp.reactions)

    def test_unfunded_command_after_one_day_is_allowed(self):
        message = self.__prepare_whatsapp_message("/settings")
        self.__save_prior_message("prior-command", "/help", datetime.now() - timedelta(days = 2))

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(len(self.whatsapp.get_sent_messages(str(message.chat.external_id))), 1)
        self.assertAlmostEqual(self.di.user_repo.get(message.author.id).credit_balance, -0.4)

    def test_unfunded_command_with_two_recent_commands_reacts(self):
        message = self.__prepare_whatsapp_message("/settings")
        self.__save_prior_message("prior-command-1", "/help", datetime.now() - timedelta(days = 6))
        self.__save_prior_message("prior-command-2", "/start", datetime.now() - timedelta(days = 8))

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(self.whatsapp.get_sent_messages(str(message.chat.external_id)), [])
        self.assertEqual(
            self.whatsapp.reactions[(str(message.chat.external_id), message.message.message_id)],
            "👎",
        )

    def test_unfunded_command_after_seven_days_is_allowed(self):
        message = self.__prepare_whatsapp_message("/settings")
        self.__save_prior_message("prior-command-1", "/help", datetime.now() - timedelta(days = 8))
        self.__save_prior_message("prior-command-2", "/start", datetime.now() - timedelta(days = 9))

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(len(self.whatsapp.get_sent_messages(str(message.chat.external_id))), 1)
        self.assertAlmostEqual(self.di.user_repo.get(message.author.id).credit_balance, -0.4)

    def test_unfunded_command_with_three_recent_commands_reacts(self):
        message = self.__prepare_whatsapp_message("/settings")
        self.__save_prior_message("prior-command-1", "/help", datetime.now() - timedelta(days = 29))
        self.__save_prior_message("prior-command-2", "/start", datetime.now() - timedelta(days = 29, hours = 1))
        self.__save_prior_message("prior-command-3", "/connect", datetime.now() - timedelta(days = 29, hours = 2))

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(self.whatsapp.get_sent_messages(str(message.chat.external_id)), [])
        self.assertEqual(
            self.whatsapp.reactions[(str(message.chat.external_id), message.message.message_id)],
            "👎",
        )

    def test_command_history_paginates_past_filler_messages(self):
        message = self.__prepare_whatsapp_message("/settings")
        now = datetime.now()
        self.__save_prior_message("prior-command", "/help", now - timedelta(hours = 12))
        for index in range(12):
            self.__save_prior_message(
                f"filler-{index}",
                "not a command",
                now - timedelta(minutes = index + 1),
            )

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(self.whatsapp.get_sent_messages(str(message.chat.external_id)), [])
        self.assertEqual(
            self.whatsapp.reactions[(str(message.chat.external_id), message.message.message_id)],
            "👎",
        )

    def test_expired_command_history_is_ignored(self):
        message = self.__prepare_whatsapp_message("/settings")
        self.__save_prior_message("prior-command", "/help", datetime.now() - timedelta(days = 31))

        self.assertFalse(self.service.process_message(message, command_only = True))

        self.assertEqual(len(self.whatsapp.get_sent_messages(str(message.chat.external_id))), 1)
        self.assertAlmostEqual(self.di.user_repo.get(message.author.id).credit_balance, -0.4)

    def test_command_only_allows_nested_sends_then_reacts_to_next_execution(self):
        first_command = self.__prepare_whatsapp_message("/connect INVALID-KEY", credit_balance = 0.4)

        self.assertFalse(self.service.process_message(first_command, command_only = True))
        self.assertEqual(len(self.whatsapp.get_sent_messages(str(first_command.chat.external_id))), 2)
        self.assertAlmostEqual(self.di.user_repo.get(first_command.author.id).credit_balance, -0.4)

        second_message = self.di.chat_message_repo.save(domain.chat_message(
            chat_id = first_command.chat.chat_id,
            author_id = first_command.author.id,
            message_id = "message-2",
            sent_at = datetime.now() + timedelta(seconds = 1),
            text = "/help",
            ingestion_order = None,
        ))
        second_command = replace(
            first_command,
            message = second_message,
            raw_message_text = "/help",
        )

        self.assertFalse(self.service.process_message(second_command, command_only = True))
        self.assertEqual(len(self.whatsapp.get_sent_messages(str(first_command.chat.external_id))), 2)
        self.assertAlmostEqual(self.di.user_repo.get(first_command.author.id).credit_balance, -0.4)
        self.assertEqual(
            self.whatsapp.reactions[(str(first_command.chat.external_id), second_message.message_id)],
            "👎",
        )

    def test_obsolete_timer_noops_and_latest_timer_replies_once(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        first = self.service.record(self.ingested.message, is_addressed = True)
        message = self.di.chat_message_repo.save(domain.chat_message(
            chat_id = self.ingested.chat.chat_id,
            author_id = self.ingested.author.id,
            message_id = "message-2",
            ingestion_order = None,
            sent_at = self.ingested.message.sent_at + timedelta(seconds = 1),
            text = "Another message",
        ))
        latest = self.service.record(message, is_addressed = True)
        self.model.responses.append(external.ai_message(content = "Combined reply"))

        self.assertFalse(asyncio.run(self.service.process_after_quiet_period(first)))
        self.assertEqual(self.telegram.get_sent_messages("123"), [])
        self.assertTrue(asyncio.run(self.service.process_after_quiet_period(latest)))
        self.assertFalse(asyncio.run(self.service.process_after_quiet_period(latest)))

        self.assertEqual([message["text"] for message in self.telegram.get_sent_messages("123")], ["Combined reply"])
        self.assertIn("hello", str(self.model.prompts))
        self.assertIn("Another message", str(self.model.prompts))

    def test_messages_arriving_during_processing_receive_a_followup_reply(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        scheduled = self.service.record(self.ingested.message, is_addressed = True)

        def respond_with_another_message_waiting() -> BaseMessage:
            message = self.di.chat_message_repo.save(domain.chat_message(
                chat_id = self.ingested.chat.chat_id,
                author_id = self.ingested.author.id,
                message_id = "message-2",
                ingestion_order = None,
                sent_at = self.ingested.message.sent_at + timedelta(seconds = 1),
                text = "One more question",
            ))
            self.service.record(message, is_addressed = True)
            return external.ai_message(content = "First reply")

        self.model.responses.extend([
            respond_with_another_message_waiting,
            external.ai_message(content = "Followup reply"),
        ])

        self.assertTrue(asyncio.run(self.service.process_after_quiet_period(scheduled)))

        self.assertEqual(
            [message["text"] for message in self.telegram.get_sent_messages("123")],
            ["First reply", "Followup reply"],
        )
        self.assertIsInstance(self.model.prompts[1][-2], AIMessage)
        self.assertEqual(self.model.prompts[1][-2].content, "First reply")
        self.assertIsInstance(self.model.prompts[1][-1], HumanMessage)
        self.assertIn("One more question", str(self.model.prompts[1][-1].content))

    def test_stale_processing_lock_recovers_on_followup_message(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        first = self.service.record(self.ingested.message, is_addressed = True)
        self.assertIsNotNone(self.di.chat_message_burst_repo.claim(first, stale_after_s = 60))
        stuck_row = self.di.db.query(ChatMessageBurstDB).one()
        stuck_row.processing_started_at = stuck_row.processing_started_at - timedelta(minutes = 10)
        self.di.db.commit()

        followup_message = self.di.chat_message_repo.save(domain.chat_message(
            chat_id = self.ingested.chat.chat_id,
            author_id = self.ingested.author.id,
            message_id = "message-2",
            ingestion_order = None,
            sent_at = self.ingested.message.sent_at + timedelta(seconds = 1),
            text = "Still there?",
        ))
        followup_scheduled = self.service.record(followup_message, is_addressed = True)
        self.model.responses.append(external.ai_message(content = "Recovered reply"))

        self.assertTrue(asyncio.run(self.service.process_after_quiet_period(followup_scheduled)))

        self.assertEqual([message["text"] for message in self.telegram.get_sent_messages("123")], ["Recovered reply"])
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_cancellation_during_claim_releases_processing_lock(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        scheduled = self.service.record(self.ingested.message, is_addressed = True)
        claim_committed = Event()
        allow_claim_return = Event()
        intercepted = False
        engine = self.di.db.get_bind()

        def on_commit(_connection):
            nonlocal intercepted
            if not intercepted:
                intercepted = True
                claim_committed.set()
                allow_claim_return.wait(timeout = 5)

        event.listen(engine, "commit", on_commit)
        self.addCleanup(event.remove, engine, "commit", on_commit)

        async def run_and_cancel_during_claim() -> None:
            task = asyncio.create_task(self.service.process_after_quiet_period(scheduled))
            self.assertTrue(await asyncio.to_thread(claim_committed.wait, 5))
            task.cancel()
            await asyncio.sleep(0)
            allow_claim_return.set()
            with self.assertRaises(asyncio.CancelledError):
                await task

        asyncio.run(run_and_cancel_during_claim())

        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_repeated_cancellation_during_processing_shields_finalization(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0
        scheduled = self.service.record(self.ingested.message, is_addressed = True)
        processing_started = Event()
        release_model = Event()

        def slow_response() -> BaseMessage:
            processing_started.set()
            release_model.wait(timeout = 5)
            return external.ai_message(content = "Interrupted reply")

        self.model.responses.append(slow_response)

        executor = ThreadPoolExecutor(max_workers = 1)

        async def run_and_double_cancel() -> None:
            asyncio.get_running_loop().set_default_executor(executor)
            try:
                task = asyncio.create_task(self.service.process_after_quiet_period(scheduled))
                while not processing_started.is_set():
                    await asyncio.sleep(0.005)
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
                release_model.set()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            finally:
                release_model.set()

        try:
            asyncio.run(run_and_double_cancel())
        finally:
            executor.shutdown(wait = True)

        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_lease_heartbeat_renews_lock_during_long_processing(self):
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        self.addCleanup(
            setattr,
            message_burst_service,
            "LEASE_HEARTBEAT_INTERVAL_S",
            message_burst_service.LEASE_HEARTBEAT_INTERVAL_S,
        )
        config.chat_burst_quiet_period_s = 0
        message_burst_service.LEASE_HEARTBEAT_INTERVAL_S = 0.02
        scheduled = self.service.record(self.ingested.message, is_addressed = True)
        processing_started = Event()
        release_model = Event()

        def slow_response() -> BaseMessage:
            processing_started.set()
            release_model.wait(timeout = 5)
            return external.ai_message(content = "Long task reply")

        self.model.responses.append(slow_response)

        async def run_and_observe_heartbeat() -> bool:
            task = asyncio.create_task(self.service.process_after_quiet_period(scheduled))
            try:
                while not processing_started.is_set():
                    await asyncio.sleep(0.005)
                with self.di.new_session() as db:
                    row = db.query(ChatMessageBurstDB).one()
                    initial_started_at = row.processing_started_at
                self.assertIsNotNone(initial_started_at)
                # wait for at least one heartbeat tick to refresh the lease timestamp
                await asyncio.sleep(0.06)
                release_model.set()
                return await task
            finally:
                release_model.set()

        self.assertTrue(asyncio.run(run_and_observe_heartbeat()))
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)
