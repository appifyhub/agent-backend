import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import stubs
from util.di_utils import di_for_tests

from db.model.chat_config import ChatConfigDB
from di.di import DI
from features.chat.config.chat_config import ChatConfig
from features.chat.config.chat_config_service import ChatConfigService
from features.integrations.integration_config import WHATSAPP_MESSAGING_WINDOW_HOURS
from features.users.user import User
from util.error_codes import CHAT_CONFIG_NOT_FOUND
from util.errors import NotFoundError


class ChatConfigServiceTest(unittest.TestCase):

    di: DI
    service: ChatConfigService
    user: User
    telegram_chat: ChatConfig
    whatsapp_chat: ChatConfig

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.service = self.di.chat_config_service
        self.user = self.di.user_repo.save(stubs.domain.user())
        self.telegram_chat = stubs.domain.chat_config(external_id = str(self.user.telegram_user_id))
        self.whatsapp_chat = stubs.domain.chat_config(
            chat_id = UUID("33333333-3333-4333-8333-c33333333333"),
            chat_type = ChatConfigDB.ChatType.whatsapp,
            external_id = self.user.whatsapp_user_id,
        )

    def __save_message(self, chat: ChatConfig, author_id: UUID, sent_at: datetime) -> None:
        self.di.chat_message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            message_id = uuid4().hex,
            author_id = author_id,
            sent_at = sent_at,
            ingestion_order = None,
        ))

    def __hours_ago(self, hours: float) -> datetime:
        return datetime.now() - timedelta(hours = hours)

    def test_no_platforms_available(self):
        result = self.service.resolve_best_notification_chat(self.user)

        self.assertIsNone(result)

    def test_find_private_chat_returns_private_chat(self):
        chat = self.di.chat_config_repo.save(self.telegram_chat)

        result = self.service.find_private_chat(self.user, ChatConfigDB.ChatType.telegram)

        self.assertEqual(result, chat)

    def test_find_private_chat_ignores_group_with_matching_external_id(self):
        self.di.chat_config_repo.save(replace(self.telegram_chat, is_private = False))

        result = self.service.find_private_chat(self.user, ChatConfigDB.ChatType.telegram)

        self.assertIsNone(result)

    def test_find_private_chat_without_platform_identity(self):
        user = replace(self.user, telegram_user_id = None)

        result = self.service.find_private_chat(user, ChatConfigDB.ChatType.telegram)

        self.assertIsNone(result)

    def test_require_platform_chat_accepts_groups_and_reports_missing_chat(self):
        group = self.di.chat_config_repo.save(replace(self.telegram_chat, is_private = False))

        self.assertEqual(self.service.require_platform_chat(group.external_id, group.chat_type), group)
        with self.assertRaises(NotFoundError) as error:
            self.service.require_platform_chat(group.external_id, ChatConfigDB.ChatType.whatsapp)
        self.assertEqual(error.exception.error_code, CHAT_CONFIG_NOT_FOUND)

    def test_telegram_no_messages_still_selected(self):
        chat = self.di.chat_config_repo.save(self.telegram_chat)

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, chat)

    def test_whatsapp_within_window(self):
        chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(chat, self.user.id, sent_at = self.__hours_ago(12))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, chat)

    def test_whatsapp_outside_window(self):
        chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(chat, self.user.id, sent_at = self.__hours_ago(WHATSAPP_MESSAGING_WINDOW_HOURS + 1))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertIsNone(result)

    def test_whatsapp_at_exact_window_boundary_is_stale(self):
        chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        now = datetime(2026, 1, 15, 12, 0, 0)
        self.__save_message(chat, self.user.id, sent_at = now - timedelta(hours = WHATSAPP_MESSAGING_WINDOW_HOURS))

        with patch("features.chat.config.chat_config_service.datetime") as clock:
            clock.now.return_value = now
            result = self.service.resolve_best_notification_chat(self.user)

        self.assertIsNone(result)

    def test_both_eligible_whatsapp_more_recent(self):
        telegram_chat = self.di.chat_config_repo.save(self.telegram_chat)
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(telegram_chat, self.user.id, sent_at = self.__hours_ago(10))
        self.__save_message(whatsapp_chat, self.user.id, sent_at = self.__hours_ago(2))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, whatsapp_chat)

    def test_both_eligible_telegram_more_recent(self):
        telegram_chat = self.di.chat_config_repo.save(self.telegram_chat)
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(telegram_chat, self.user.id, sent_at = self.__hours_ago(2))
        self.__save_message(whatsapp_chat, self.user.id, sent_at = self.__hours_ago(10))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, telegram_chat)

    def test_both_eligible_same_time_prefers_telegram(self):
        telegram_chat = self.di.chat_config_repo.save(self.telegram_chat)
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        same_time = self.__hours_ago(2)
        self.__save_message(telegram_chat, self.user.id, sent_at = same_time)
        self.__save_message(whatsapp_chat, self.user.id, sent_at = same_time)

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, telegram_chat)

    def test_both_eligible_whatsapp_selected_when_telegram_has_no_messages(self):
        self.di.chat_config_repo.save(self.telegram_chat)
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(whatsapp_chat, self.user.id, sent_at = self.__hours_ago(2))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, whatsapp_chat)

    def test_whatsapp_outside_window_telegram_available(self):
        telegram_chat = self.di.chat_config_repo.save(self.telegram_chat)
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(telegram_chat, self.user.id, sent_at = self.__hours_ago(48))
        self.__save_message(whatsapp_chat, self.user.id, sent_at = self.__hours_ago(WHATSAPP_MESSAGING_WINDOW_HOURS + 2))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertEqual(result, telegram_chat)

    def test_non_private_chat_excluded(self):
        self.di.chat_config_repo.save(stubs.domain.chat_config(
            external_id = self.telegram_chat.external_id,
            is_private = False,
        ))

        result = self.service.resolve_best_notification_chat(self.user)

        self.assertIsNone(result)

    def test_whatsapp_ignores_messages_from_other_authors(self):
        whatsapp_chat = self.di.chat_config_repo.save(self.whatsapp_chat)
        self.__save_message(whatsapp_chat, uuid4(), sent_at = self.__hours_ago(0.5))

        self.assertIsNone(self.service.resolve_best_notification_chat(self.user))

        self.__save_message(whatsapp_chat, self.user.id, sent_at = self.__hours_ago(2))

        self.assertEqual(self.service.resolve_best_notification_chat(self.user), whatsapp_chat)
