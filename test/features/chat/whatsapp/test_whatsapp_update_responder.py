import asyncio
from datetime import datetime
from typing import cast
from unittest import TestCase
from uuid import UUID

from fakes.fake_chat_model import FakeChatModel
from fakes.fake_whatsapp_bot_api import FakeWhatsAppBotAPI
from stubs import domain, external
from util.di_utils import FakeInterceptor, di_for_tests

from db.model.chat_config import ChatConfigDB
from di.di import DI
from di.execution_context import AuthContext, AuthType
from features.chat.chat_agent import ChatAgent
from features.chat.config.chat_config import ChatConfig
from features.chat.whatsapp.whatsapp_update_responder import respond_to_update
from features.users.user import User
from util.config import config


class WhatsAppUpdateResponderTest(TestCase):

    di: DI
    api: FakeWhatsAppBotAPI
    model: FakeChatModel
    author: User
    chat: ChatConfig
    agent_auth: list[AuthContext | None]

    def setUp(self):
        self.agent_auth = []
        interceptor = FakeInterceptor()
        interceptor.register_factory(ChatAgent, lambda request: self.agent_auth.append(request.di.context.auth))
        self.di = self.enterContext(di_for_tests(interceptor))
        self.author = self.di.user_repo.save(domain.user(whatsapp_user_id = "1"))
        self.chat = self.di.chat_config_repo.save(domain.chat_config(
            external_id = "1",
            chat_type = ChatConfigDB.ChatType.whatsapp,
        ))
        self.api = cast(FakeWhatsAppBotAPI, self.di.whatsapp_bot_api)
        self.model = cast(FakeChatModel, self.di.base_chat_langchain_model(domain.configured_tool()))
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0

    def test_null_and_empty_webhook_collections_are_ignored(self):
        updates = [
            external.whatsapp_update(entry = None),
            external.whatsapp_update(entry = []),
            external.whatsapp_update(entry = [external.whatsapp_entry(changes = None)]),
            external.whatsapp_update(entry = [external.whatsapp_entry(changes = [])]),
            external.whatsapp_update(entry = [external.whatsapp_entry(changes = [
                external.whatsapp_change(value = external.whatsapp_value(statuses = None)),
            ])]),
            external.whatsapp_update(entry = [external.whatsapp_entry(changes = [
                external.whatsapp_change(value = external.whatsapp_value(statuses = [])),
            ])]),
        ]

        for update in updates:
            with self.subTest(update = update):
                self.assertFalse(asyncio.run(respond_to_update(update, auth = None)))

    def test_free_sent_status_refunds_private_recipient_delivery(self):
        self.di.chat_membership_repo.save(domain.chat_membership(
            user_id = self.author.id,
            chat_id = self.chat.chat_id,
        ))
        self.di.spending_service.charge_for_message_delivery(self.chat, self.author.id)
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(statuses = [external.whatsapp_message_status(
                recipient_id = self.chat.external_id,
                pricing = external.whatsapp_status_pricing(
                    billable = False,
                    type = "free_customer_service",
                ),
            )]),
        )])])

        result = asyncio.run(respond_to_update(update, auth = None))

        record = self.di.usage_record_repo.get_by_user(self.author.id)[0]
        self.assertTrue(result)
        self.assertEqual(self.di.user_repo.get(self.author.id), self.author)
        self.assertEqual(record.api_call_cost_credits, 0.0)
        self.assertEqual(record.total_cost_credits, 0.0)
        self.assertTrue(record.is_delivery_reconciled)

    def test_regular_sent_group_status_reconciles_only_participant_delivery(self):
        recipient = self.di.user_repo.save(domain.user(
            id = UUID("33333333-3333-4333-8333-b33333333333"),
            telegram_user_id = None,
            telegram_username = None,
            telegram_chat_id = None,
            whatsapp_user_id = "2",
            connect_key = "OTHER-USER",
        ))
        group = self.di.chat_config_repo.save(domain.chat_config(
            external_id = "group-1",
            chat_type = ChatConfigDB.ChatType.whatsapp,
            is_private = False,
        ))
        for member in (self.author, recipient):
            self.di.chat_membership_repo.save(domain.chat_membership(
                user_id = member.id,
                chat_id = group.chat_id,
            ))
        self.di.spending_service.charge_for_message_delivery(group, self.author.id)
        charged_author = self.di.user_repo.get(self.author.id)
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(statuses = [external.whatsapp_message_status(
                recipient_id = group.external_id,
                recipient_type = "group",
                recipient_participant_id = recipient.whatsapp_user_id,
            )]),
        )])])

        result = asyncio.run(respond_to_update(update, auth = None))

        records = {
            record.counterpart_id: record
            for record in self.di.usage_record_repo.get_by_user(self.author.id)
        }
        self.assertTrue(result)
        self.assertEqual(self.di.user_repo.get(self.author.id), charged_author)
        self.assertTrue(records[recipient.id].is_delivery_reconciled)
        self.assertFalse(records[self.author.id].is_delivery_reconciled)

    def test_non_sent_status_does_not_reconcile_delivery(self):
        self.di.chat_membership_repo.save(domain.chat_membership(
            user_id = self.author.id,
            chat_id = self.chat.chat_id,
        ))
        self.di.spending_service.charge_for_message_delivery(self.chat, self.author.id)
        charged_author = self.di.user_repo.get(self.author.id)
        pending = self.di.usage_record_repo.get_by_user(self.author.id)[0]
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(statuses = [external.whatsapp_message_status(
                status = "delivered",
                recipient_id = self.chat.external_id,
                pricing = external.whatsapp_status_pricing(
                    billable = False,
                    type = "free_customer_service",
                ),
            )]),
        )])])

        self.assertFalse(asyncio.run(respond_to_update(update, auth = None)))
        self.assertEqual(self.di.user_repo.get(self.author.id), charged_author)
        self.assertEqual(self.di.usage_record_repo.get_by_user(self.author.id), [pending])

    def test_photo_and_prompt_deliver_one_reply(self):
        self.api.downloads["photo"] = b"image content"
        self.model.responses.append(external.ai_message(content = "Photo description"))
        timestamp = str(int(datetime.now().timestamp()))
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(messages = [
                external.whatsapp_message(
                    id = "photo-message",
                    timestamp = timestamp,
                    type = "image",
                    text = None,
                    image = external.whatsapp_media_attachment(id = "photo"),
                    **{"from": "1"},
                ),
                external.whatsapp_message(
                    id = "prompt-message",
                    timestamp = timestamp,
                    text = external.whatsapp_text(body = "Describe these"),
                    **{"from": "1"},
                ),
            ]),
        )])])

        self.assertTrue(asyncio.run(respond_to_update(update, auth = None)))
        self.assertEqual(self.agent_auth, [None])
        self.assertIsNotNone(self.di.chat_message_repo.get(self.chat.chat_id, "photo-message"))
        self.assertEqual(self.api.read_messages, {"prompt-message"})
        self.assertEqual([message["text"] for message in self.api.get_sent_messages("1")], ["Photo description"])

    def test_command_and_prompt_each_get_a_reply(self):
        self.model.responses.append(external.ai_message(content = "Hello back"))
        timestamp = str(int(datetime.now().timestamp()))
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(messages = [
                external.whatsapp_message(
                    id = "command",
                    timestamp = timestamp,
                    text = external.whatsapp_text(body = "/help"),
                    **{"from": "1"},
                ),
                external.whatsapp_message(
                    id = "prompt",
                    timestamp = timestamp,
                    text = external.whatsapp_text(body = "Hello"),
                    **{"from": "1"},
                ),
            ]),
        )])])

        auth = AuthContext(kind = AuthType.whatsapp_signature)
        self.assertTrue(asyncio.run(respond_to_update(update, auth)))
        self.assertEqual(self.agent_auth, [auth, auth])
        self.assertEqual(
            [message["text"] for message in self.api.get_sent_messages("1")],
            ["⚙️ https://example.com/short", "Hello back"],
        )

    def test_async_responder_processes_every_scheduled_burst(self):
        self.di.user_repo.save(domain.user(
            id = UUID("33333333-3333-4333-8333-b33333333333"),
            telegram_user_id = None,
            telegram_username = None,
            telegram_chat_id = None,
            whatsapp_user_id = "2",
            connect_key = "OTHER-USER",
        ))
        self.model.responses.extend([
            external.ai_message(content = "First reply"),
            external.ai_message(content = "Second reply"),
        ])
        update = external.whatsapp_update(entry = [external.whatsapp_entry(changes = [external.whatsapp_change(
            value = external.whatsapp_value(messages = [
                external.whatsapp_message(
                    id = "first",
                    timestamp = str(int(datetime.now().timestamp())),
                    **{"from": "1"},
                ),
                external.whatsapp_message(
                    id = "second",
                    timestamp = str(int(datetime.now().timestamp())),
                    **{"from": "2"},
                ),
            ]),
        )])])

        result = asyncio.run(respond_to_update(update, auth = None))

        self.assertTrue(result)
        first = self.api.get_sent_messages("1")
        second = self.api.get_sent_messages("2")
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertCountEqual([message["text"] for message in first + second], ["First reply", "Second reply"])
        self.assertEqual(self.api.read_messages, {"first", "second"})
