import asyncio
from datetime import datetime
from threading import Event
from typing import cast
from unittest import TestCase
from uuid import UUID

from fakes.fake_chat_model import FakeChatModel
from fakes.fake_telegram_bot_api import FakeTelegramBotAPI
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from stubs import domain, external
from util.di_utils import FakeInterceptor, di_for_tests

from db.model.chat_config import ChatConfigDB
from di.di import DI
from di.execution_context import AuthContext, AuthType
from features.chat.chat_agent import ChatAgent
from features.chat.telegram.telegram_update_responder import respond_to_update
from features.integrations.integrations import resolve_agent_user, resolve_external_handle
from util.config import config


class TelegramUpdateResponderTest(TestCase):

    di: DI
    api: FakeTelegramBotAPI
    model: FakeChatModel
    agent_auth: list[AuthContext | None]

    def setUp(self):
        self.agent_auth = []
        interceptor = FakeInterceptor()
        interceptor.register_factory(ChatAgent, lambda request: self.agent_auth.append(request.di.context.auth))
        self.di = self.enterContext(di_for_tests(interceptor))
        self.di.user_repo.save(domain.user())
        self.di.chat_config_repo.save(domain.chat_config(external_id = "123456789"))
        self.api = cast(FakeTelegramBotAPI, self.di.telegram_bot_api)
        self.model = cast(FakeChatModel, self.di.base_chat_langchain_model(domain.configured_tool()))
        self.addCleanup(setattr, config, "chat_burst_quiet_period_s", config.chat_burst_quiet_period_s)
        config.chat_burst_quiet_period_s = 0

    def test_command_sends_help_without_calling_the_model(self):
        chat_type = ChatConfigDB.ChatType.telegram
        handle = resolve_external_handle(resolve_agent_user(chat_type), chat_type)
        update = external.telegram_update(message = external.telegram_message(
            text = f"/help@{handle}",
            date = int(datetime.now().timestamp()),
            **{"from": external.telegram_user()},
        ))

        auth = AuthContext(kind = AuthType.telegram_secret)
        asyncio.run(respond_to_update(update, auth))

        self.assertEqual(self.agent_auth, [auth])
        self.assertEqual(len(self.api.get_sent_messages("123456789")), 1)
        self.assertEqual(self.api.get_sent_messages("123456789")[0]["link_url"], "https://example.com/short")
        self.assertEqual(self.model.prompts, [])

    def test_async_responder_delivers_reply(self):
        self.model.responses.append(external.ai_message(content = "Hello back"))
        update = external.telegram_update(message = external.telegram_message(
            text = "Hello",
            date = int(datetime.now().timestamp()),
            **{"from": external.telegram_user()},
        ))

        auth = AuthContext(kind = AuthType.telegram_secret)
        result = asyncio.run(respond_to_update(update, auth))

        self.assertTrue(result)
        self.assertEqual(self.agent_auth, [auth])
        self.assertEqual([message["text"] for message in self.api.get_sent_messages("123456789")], ["Hello back"])

    def test_unaddressed_group_followup_during_processing_does_not_trigger_second_reply(self):
        chat_type = ChatConfigDB.ChatType.telegram
        handle = resolve_external_handle(resolve_agent_user(chat_type), chat_type)
        group_chat = external.telegram_chat(id = -100123456, type = "supergroup", title = "Group")
        sender = external.telegram_user(id = 123456789, username = "mark_johnson")
        self.di.chat_config_repo.save(chat_config = domain.chat_config(
            chat_id = UUID("44444444-4444-4444-8444-b44444444444"),
            external_id = "-100123456",
            is_private = False,
            reply_chance_percent = 0,
        ))
        self.api.members[("-100123456", "123456789")] = external.telegram_chat_member(user = sender)
        first_llm_started = Event()
        release_first_llm = Event()

        def first_response() -> BaseMessage:
            first_llm_started.set()
            release_first_llm.wait(timeout = 5)
            return external.ai_message(content = "First reply")

        self.model.responses.extend([first_response, external.ai_message(content = "Unwanted second reply")])
        now = int(datetime.now().timestamp())
        first_update = external.telegram_update(update_id = 1, message = external.telegram_message(
            chat = group_chat,
            message_id = 1,
            text = f"@{handle} first question",
            date = now,
            **{"from": sender},
        ))
        second_update = external.telegram_update(update_id = 2, message = external.telegram_message(
            chat = group_chat,
            message_id = 2,
            text = "talking to another human in the group",
            date = now + 1,
            **{"from": sender},
        ))
        auth = AuthContext(kind = AuthType.telegram_secret)

        # hold the first LLM call in flight while the unaddressed follow-up update is ingested
        async def scenario() -> None:
            first_task = asyncio.create_task(respond_to_update(first_update, auth))
            self.assertTrue(await asyncio.to_thread(first_llm_started.wait, 5))
            second_task = asyncio.create_task(respond_to_update(second_update, auth))
            await asyncio.sleep(0.05)
            release_first_llm.set()
            await asyncio.gather(first_task, second_task)

        asyncio.run(scenario())

        self.assertEqual([message["text"] for message in self.api.get_sent_messages("-100123456")], ["First reply"])
        self.assertEqual(len(self.model.prompts), 1)

    def test_concurrent_group_mentions_from_two_authors_do_not_answer_unanswered_thread_twice(self):
        chat_type = ChatConfigDB.ChatType.telegram
        handle = resolve_external_handle(resolve_agent_user(chat_type), chat_type)
        group_chat = external.telegram_chat(id = -100777777, type = "supergroup", title = "Group")
        first_sender = external.telegram_user(id = 123456789, username = "mark_johnson")
        second_sender = external.telegram_user(id = 987654321, first_name = "Alice", username = "alice")
        self.di.user_repo.save(user = domain.user(
            id = UUID("33333333-3333-4333-8333-b33333333333"),
            full_name = "Alice",
            telegram_username = "alice",
            telegram_chat_id = "987654321",
            telegram_user_id = 987654321,
            whatsapp_user_id = "whatsapp-alice",
            connect_key = "ALIC-TEST-2026",
        ))
        self.di.chat_config_repo.save(chat_config = domain.chat_config(
            chat_id = UUID("55555555-5555-4555-8555-b55555555555"),
            external_id = "-100777777",
            is_private = False,
            reply_chance_percent = 0,
        ))
        self.api.members[("-100777777", "123456789")] = external.telegram_chat_member(user = first_sender)
        self.api.members[("-100777777", "987654321")] = external.telegram_chat_member(user = second_sender)
        first_llm_started = Event()
        release_first_llm = Event()

        def first_response() -> BaseMessage:
            first_llm_started.set()
            release_first_llm.wait(timeout = 5)
            return external.ai_message(content = "First reply")

        self.model.responses.extend([first_response, external.ai_message(content = "Second reply")])
        now = int(datetime.now().timestamp())
        first_update = external.telegram_update(update_id = 1, message = external.telegram_message(
            chat = group_chat,
            message_id = 1,
            text = f"@{handle} should we pick plan X?",
            date = now,
            **{"from": first_sender},
        ))
        second_update = external.telegram_update(update_id = 2, message = external.telegram_message(
            chat = group_chat,
            message_id = 2,
            text = f"@{handle} or plan Y?",
            date = now + 1,
            **{"from": second_sender},
        ))
        auth = AuthContext(kind = AuthType.telegram_secret)

        # ingest the second author's mention while the first author's LLM turn is still running
        async def scenario() -> None:
            first_task = asyncio.create_task(respond_to_update(first_update, auth))
            self.assertTrue(await asyncio.to_thread(first_llm_started.wait, 5))
            second_task = asyncio.create_task(respond_to_update(second_update, auth))
            await asyncio.sleep(0.05)
            release_first_llm.set()
            await asyncio.gather(first_task, second_task)

        asyncio.run(scenario())

        # verify the serialized second prompt sees the first bot reply before the new human turn
        sent_texts = [message["text"] for message in self.api.get_sent_messages("-100777777")]
        self.assertEqual(sent_texts, ["First reply", "Second reply"])
        self.assertEqual(len(self.model.prompts), 2)
        self.assertIsInstance(self.model.prompts[1][-2], AIMessage)
        self.assertEqual(self.model.prompts[1][-2].content, "First reply")
        self.assertIsInstance(self.model.prompts[1][-1], HumanMessage)
        self.assertIn("or plan Y?", str(self.model.prompts[1][-1].content))
