from langchain_core.messages import HumanMessage, SystemMessage

from db.model.user import UserDB
from di.di import DI
from features.accounting.usage.decorators.chat_model_usage_tracking_decorator import ChatModelUsageTrackingDecorator
from features.chat.config.chat_config import ChatConfig
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.integrations import prompt_resolvers
from features.integrations.integrations import lookup_user_by_handle, resolve_agent_user, resolve_external_id
from util import log
from util.error_codes import (
    INSUFFICIENT_CREDITS,
    MISSING_CHAT_CONTEXT,
    NO_PRIVATE_CHAT,
    NOT_DEVELOPER,
    TARGET_CHAT_NOT_FOUND,
    TARGET_USER_NOT_FOUND,
)
from util.errors import AuthorizationError, ConfigurationError, NotFoundError, ValidationError
from util.functions import parse_ai_message_content


class DevAnnouncementsService:

    TOOL_TYPE: ToolType = ToolType.copywriting

    __raw_message: str
    __copywriter: ChatModelUsageTrackingDecorator
    __target_chat: ChatConfig | None
    __di: DI

    def __init__(
        self,
        raw_message: str,
        target_handle: str | None,
        configured_tool: ConfiguredTool,
        di: DI,
    ):
        self.__di = di
        self.__target_chat = None
        self.__validate(target_handle)
        self.__raw_message = raw_message
        self.__copywriter = di.chat_langchain_model(configured_tool)

    def __validate(self, target_handle: str | None):
        log.t("Validating initiator permissions")
        if self.__di.context.initiator.group < UserDB.Group.developer:
            raise AuthorizationError(f"Initiator '{self.__di.context.initiator.id.hex}' is not a developer", NOT_DEVELOPER)
        if self.__di.context.origin is None:
            raise ConfigurationError("An origin chat is required for developer announcements", MISSING_CHAT_CONTEXT)

        log.t(f"Validating target user data of {self.__di.context.origin.chat_type.value}/'@{target_handle}'")
        if target_handle:
            target_user = lookup_user_by_handle(target_handle, self.__di.context.origin.chat_type, self.__di.user_repo)
            if not target_user:
                raise NotFoundError(f"Target user '{target_handle}' not found", TARGET_USER_NOT_FOUND)

            # check if user has external ID for the current platform
            external_id = resolve_external_id(target_user, self.__di.context.origin.chat_type) or ""
            if not external_id:
                raise AuthorizationError(f"Target user '{target_handle}' has no external ID for {self.__di.context.origin.chat_type.value}", NO_PRIVATE_CHAT)  # ruff: ignore[line-too-long]

            self.__target_chat = self.__di.chat_config_repo.get_by_external_identifiers(external_id, self.__di.context.origin.chat_type)  # ruff: ignore[line-too-long]
            if not self.__target_chat:
                raise NotFoundError(f"Target chat '{external_id}' not found", TARGET_CHAT_NOT_FOUND)

    def execute(self) -> dict:
        log.t(f"Executing announcement from {self.__di.context.initiator.id.hex}")
        target_chats: list[ChatConfig]
        if self.__target_chat:
            log.t(f"  Target chat: {self.__target_chat.chat_id}")
            target_chats = [self.__target_chat]
        else:
            log.t("  Targeting all chats")
            # we compare external IDs because user objects contain only those
            initiator_external_id = resolve_external_id(self.__di.context.initiator, self.__di.context.origin.chat_type) or ""
            agent_user = resolve_agent_user(self.__di.context.origin.chat_type)
            bot_external_id = resolve_external_id(agent_user, self.__di.context.origin.chat_type) or ""
            target_chats_all = self.__di.chat_config_repo.get_all(limit = 2048)
            target_chats = [
                chat
                for chat in target_chats_all
                if chat.external_id not in [bot_external_id, initiator_external_id]
            ]

        summaries_created: int = 0
        chats_notified: int = 0

        # translate and notify for each chat
        translations = self.__di.translations_cache
        for chat in target_chats:
            try:
                scoped_di = self.__di.with_target(chat = chat)
                scoped_di.spending_service.validate_message_delivery_pre_flight(chat, scoped_di.context.initiator.id)
                summary = translations.get(chat.language_name, chat.language_iso_code)
                if not summary:
                    system_prompt = prompt_resolvers.copywriting_system_announcement(chat.chat_type, chat)
                    messages = [SystemMessage(system_prompt), HumanMessage(self.__raw_message)]
                    answer = self.__copywriter.invoke(messages)
                    content = parse_ai_message_content(answer)
                    summary = translations.save(content, chat.language_name, chat.language_iso_code)
                    summaries_created += 1
                scoped_di.platform_bot_sdk().send_text_message(scoped_di.target.chat, summary)
                chats_notified += 1
            except Exception as e:
                if isinstance(e, ValidationError) and e.error_code == INSUFFICIENT_CREDITS:
                    log.w(f"Skipping announcement for chat #{chat.chat_id} due to insufficient delivery credits")
                else:
                    log.e(f"Announcement failed for chat #{chat.chat_id}", e)

        log.i(f"Chats: {len(target_chats)}, summaries created: {summaries_created}, notified: {chats_notified}")
        return {
            "chats_selected": len(target_chats),
            "chats_notified": chats_notified,
            "summaries_created": summaries_created,
        }
