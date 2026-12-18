from datetime import datetime, timedelta

from db.model.chat_config import ChatConfigDB
from di.di import DI
from features.chat.config.chat_config import ChatConfig
from features.integrations.integration_config import WHATSAPP_MESSAGING_WINDOW_HOURS
from features.integrations.integrations import resolve_external_id
from features.users.user import User
from util.error_codes import CHAT_CONFIG_NOT_FOUND
from util.errors import NotFoundError


class ChatConfigService:

    __di: DI

    def __init__(self, di: DI):
        self.__di = di

    def find_private_chat(self, user: User, chat_type: ChatConfigDB.ChatType) -> ChatConfig | None:
        external_id = resolve_external_id(user, chat_type)
        if not external_id:
            return None
        chat = self.__di.chat_config_repo.get_by_external_identifiers(external_id, chat_type)
        return chat if chat and chat.is_private else None

    def require_platform_chat(self, platform_chat_id: str, chat_type: ChatConfigDB.ChatType) -> ChatConfig:
        chat = self.__di.chat_config_repo.get_by_external_identifiers(platform_chat_id, chat_type)
        if chat is None:
            raise NotFoundError(f"Chat config not found for chat: {platform_chat_id}", CHAT_CONFIG_NOT_FOUND)
        return chat

    def resolve_best_notification_chat(self, user: User) -> ChatConfig | None:
        telegram = self.find_private_chat(user, ChatConfigDB.ChatType.telegram)
        whatsapp = self.find_private_chat(user, ChatConfigDB.ChatType.whatsapp)

        # no WhatsApp -> return Telegram or None
        if whatsapp is None:
            return telegram

        # WhatsApp not eligible -> return Telegram or None
        whatsapp_time = self.__get_last_user_message_time(whatsapp, user)
        if whatsapp_time is None or datetime.now() - whatsapp_time >= timedelta(hours = WHATSAPP_MESSAGING_WINDOW_HOURS):
            return telegram

        # Telegram eligible -> prioritize it over WhatsApp as it's more feature-rich
        if telegram is not None:
            telegram_time = self.__get_last_user_message_time(telegram, user)
            if telegram_time is not None and telegram_time >= whatsapp_time:
                return telegram

        # Telegram not eligible -> return WhatsApp or None
        return whatsapp

    def __get_last_user_message_time(self, chat: ChatConfig, user: User) -> datetime | None:
        messages = self.__di.chat_message_repo.get_latest_by_chat(chat.chat_id, limit = 1, author_id = user.id)
        return messages[0].sent_at if messages else None
