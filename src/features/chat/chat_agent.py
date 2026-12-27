import random
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar
from uuid import UUID

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import Runnable

from db.model.chat_config import ChatConfigDB
from di.di import DI
from features.chat.message.chat_message import ChatMessage
from features.chat.message.formatted_chat_message import ATTACHMENT_PLACEHOLDER_REGEX
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.integrations import prompt_resolvers
from features.integrations.integrations import (
    resolve_agent_user,
    resolve_external_handle,
    resolve_private_chat_id,
)
from util import log
from util.error_codes import (
    LLM_UNEXPECTED_RESPONSE,
    MISSING_CHAT_CONTEXT,
    NOT_CHAT_MEMBER,
    TOOL_NOT_FOUND,
    UNEXPECTED_ERROR,
)
from util.errors import AuthorizationError, ConfigurationError, ExternalServiceError, InternalError, NotFoundError, ServiceError

TMessage = TypeVar("TMessage", bound = BaseMessage)  # Generic message type
TooledChatModel = Runnable[LanguageModelInput, BaseMessage]


class ChatAgent:

    @dataclass
    class CommandHandlingResult:
        is_handled: bool
        reply: AIMessage | None = None

    TOOL_TYPE: ToolType = ToolType.chat

    __messages: list[BaseMessage]
    __trigger_message_text: str  # excludes the resolver formatting
    __explicitly_addressed: bool
    __configured_tool: ConfiguredTool | None
    __max_iterations: int
    __di: DI

    def __init__(
        self,
        trigger_message_text: str,
        trigger_message_id: str,
        cutoff_sent_at: datetime,
        cutoff_ingestion_order: int,
        explicitly_addressed: bool,
        configured_tool: ConfiguredTool | None,
        di: DI,
    ):
        if di.context.origin is None or di.context.initiator is None:
            raise ConfigurationError("An origin chat and initiator are required for the chat agent", MISSING_CHAT_CONTEXT)
        if di.context.membership is None:
            raise AuthorizationError(f"User {di.context.initiator.id} is not a member of chat {di.context.origin.chat_id}", NOT_CHAT_MEMBER)  # ruff: ignore[line-too-long]

        # initialize the basic properties
        self.__trigger_message_text = trigger_message_text
        self.__trigger_message_id = trigger_message_id
        self.__explicitly_addressed = explicitly_addressed
        self.__max_iterations = di.context.membership.max_iterations
        self.__configured_tool = configured_tool
        self.__di = di

        # load the chat history
        history_limit = di.context.membership.max_chat_history_depth
        chronological_messages = di.chat_message_repo.get_latest_by_chat(
            chat_id = di.context.origin.chat_id,
            limit = history_limit,
            cutoff_sent_at = cutoff_sent_at,
            cutoff_ingestion_order = cutoff_ingestion_order,
        )[::-1]
        # include agent replies persisted after this burst's cutoff while an earlier turn finished
        agent_user = resolve_agent_user(di.context.origin.chat_type)
        if agent_user.id is not None and history_limit > 1:
            late_agent_messages = di.chat_message_repo.get_after_cutoff(
                chat_id = di.context.origin.chat_id,
                cutoff_sent_at = cutoff_sent_at,
                cutoff_ingestion_order = cutoff_ingestion_order,
                author_id = agent_user.id,
                limit = history_limit - 1,
            )[::-1]
            if late_agent_messages:
                chronological_messages = self.__merge_late_agent_messages(
                    within_cutoff = chronological_messages,
                    late_agent_messages = late_agent_messages,
                    initiator_id = di.context.initiator.id,
                    agent_id = agent_user.id,
                )[-history_limit:]
        langchain_messages = [self.__map_to_langchain(di, message, di.context.origin.chat_type) for message in chronological_messages]  # ruff: ignore[line-too-long]
        system_prompt = prompt_resolvers.chat(
            initiator = di.context.initiator,
            origin = di.context.origin,
            membership = di.context.membership,
            tools_list = str(di.llm_tool_library.tool_names),
        )
        self.__messages = [SystemMessage(system_prompt)]
        self.__messages.extend(langchain_messages)

    @staticmethod
    def __merge_late_agent_messages(
        within_cutoff: list[ChatMessage],
        late_agent_messages: list[ChatMessage],
        initiator_id: UUID | None,
        agent_id: UUID,
    ) -> list[ChatMessage]:
        if not within_cutoff:
            return late_agent_messages
        # locate the trailing contiguous slice of messages from this burst's author
        burst_start = len(within_cutoff)
        while burst_start > 0 and within_cutoff[burst_start - 1].author_id == initiator_id:
            burst_start -= 1
        if burst_start == len(within_cutoff):
            burst_start = len(within_cutoff) - 1
        # if all recent human turns share one author, place the agent reply right before the final trigger turn
        after_previous_agent = burst_start
        while after_previous_agent > 0 and within_cutoff[after_previous_agent - 1].author_id != agent_id:
            after_previous_agent -= 1
        if burst_start == after_previous_agent and len(within_cutoff) - after_previous_agent > 1:
            burst_start = len(within_cutoff) - 1
        return [*within_cutoff[:burst_start], *late_agent_messages, *within_cutoff[burst_start:]]

    @staticmethod
    def __map_to_langchain(di: DI, message: ChatMessage, chat_type: ChatConfigDB.ChatType) -> HumanMessage | AIMessage:
        author = di.user_repo.get(message.author_id)
        return di.domain_langchain_mapper.map_to_langchain(
            author = author,
            message = message,
            chat_type = chat_type,
        )

    def __add_message(self, message: TMessage) -> TMessage:
        self.__messages.append(message)
        return message

    @property
    def __last_message(self) -> BaseMessage:
        return self.__messages[-1]

    def __route_error_to_user(self, error_text: str, emoji: str = "🤯") -> AIMessage:
        fallback = AIMessage(prompt_resolvers.simple_chat_error(error_text, emoji = emoji))
        try:
            platform_private_chat_id = resolve_private_chat_id(self.__di.context.initiator, self.__di.context.origin.chat_type)
            if not platform_private_chat_id:
                return fallback
            target_chat = self.__di.chat_config_service.require_platform_chat(platform_private_chat_id, self.__di.context.origin.chat_type)  # ruff: ignore[line-too-long]
            delivery_di = self.__di.with_target(chat = target_chat)
            self.__di.release_context()
            delivery_di.platform_bot_sdk().send_text_message(delivery_di.target.chat, str(fallback.content))
        except Exception as e:
            log.w("Failed to route error to private chat", e)
        return AIMessage("👎")

    def execute(self) -> AIMessage | None:
        log.t(f"Starting chat completion for '{self.__last_message.content}'")

        # drop empty or self-authored messages before anything else
        if not self.__is_dispatchable():
            return None

        if not self.should_reply():
            return None

        # handle user profile constraints next
        readiness_error: ServiceError | None = None
        try:
            # release the transaction before handling readiness errors or starting model work
            # note that commands are processed already (sometimes free of charge) in the burst message handler
            self.__di.spending_service.validate_message_delivery_pre_flight(self.__di.target.chat, self.__di.context.initiator.id)
            try:
                self.__di.authorization_service.require_user_is_chat_ready(self.__di.context.initiator)
            except ServiceError as e:
                readiness_error = e
        finally:
            self.__di.release_context()

        if readiness_error:
            return self.__route_error_to_user(str(readiness_error), emoji = readiness_error.emoji)

        # handle access control before doing any LLM processing
        if not self.__configured_tool:
            log.w(f"No configured tool found for #{self.__di.context.initiator.id.hex}, skipping LLM processing")
            return self.__route_error_to_user("Not configured.")

        # prepare the LLM model and connected tools
        progress_notifier = self.__di.chat_progress_notifier(self.__trigger_message_id)
        base_model = self.__di.chat_langchain_model(self.__configured_tool)
        tools_model: None | TooledChatModel = None
        try:
            tools_model = self.__di.llm_tool_library.bind_tools(base_model)
        except Exception as e:
            log.w("Failed to bind tools to the LLM model, using base model", e)

        # main flow: process the messages using the LLM
        try:
            iteration = 1
            progress_notifier.start()
            while True:
                # don't blow up the costs
                if iteration > self.__max_iterations:
                    raise InternalError(f"Reached max iterations ({self.__max_iterations}), finishing", UNEXPECTED_ERROR)

                # run the actual LLM completion
                llm_answer = (tools_model or base_model).invoke(self.__messages)
                answer = self.__add_message(llm_answer)

                # noinspection Pydantic
                if not answer.tool_calls:  # type: ignore
                    log.d(f"Iteration #{iteration} has no tool calls.")
                    if not isinstance(answer, AIMessage):
                        raise ExternalServiceError(f"Received a non-AI message from LLM: {answer}", LLM_UNEXPECTED_RESPONSE)
                    self.__remove_attachment_placeholder_content(answer)
                    log.i(f"Finishing chat response with {len(answer.content)} characters")
                    return answer

                log.d(f"Iteration #{iteration} has tool calls, processing...")
                iteration += 1

                # noinspection Pydantic
                for tool_call in answer.tool_calls:  # type: ignore
                    tool_id: Any = tool_call["id"]
                    tool_name: Any = tool_call["name"]
                    tool_args: Any = tool_call["args"]

                    log.t(f"  Processing {tool_id} / '{tool_name}' tool call")
                    tool_result: str | None = self.__di.llm_tool_library.invoke(tool_name, tool_args)
                    if not tool_result:
                        log.w(f"Tool {tool_name} not invoked!")
                        continue
                    self.__add_message(ToolMessage(tool_result, tool_call_id = tool_id))

                if not isinstance(self.__last_message, ToolMessage):
                    raise NotFoundError("Couldn't find tools to invoke!", TOOL_NOT_FOUND)
        except ServiceError as e:
            log.e("Chat completion failed (recognized error)", e)
            return self.__route_error_to_user(str(e), emoji = e.emoji)
        except Exception as e:
            log.e("Chat completion failed (unrecognized error)", e)
            emoji = e.emoji if isinstance(e, ServiceError) else "🤯"
            return self.__route_error_to_user(str(e), emoji = emoji)
        finally:
            progress_notifier.stop()

    def process_commands(self) -> CommandHandlingResult:
        try:
            result = self.__di.command_processor.execute(self.__trigger_message_text)
        except ServiceError as e:
            log.e("Command processing failed (recognized error)", e)
            message = self.__route_error_to_user(str(e), emoji = e.emoji)
            return ChatAgent.CommandHandlingResult(is_handled = True, reply = message)
        log.d(f"Command processing result is {result.status}")
        if result.status == "success":
            log.t("Command processed successfully, skipping LLM processing")
            return ChatAgent.CommandHandlingResult(is_handled = True, reply = None)
        if result.status == "failed":
            log.w("Command processing failed, replying with error message")
            message = self.__route_error_to_user(result.error_message or "Failed to process command.")
            return ChatAgent.CommandHandlingResult(is_handled = True, reply = message)
        if result.status == "ignored":
            log.t("No valid command found, continuing with normal processing")
            return ChatAgent.CommandHandlingResult(is_handled = False, reply = None)
        message = self.__route_error_to_user("Confused with processing command.")
        return ChatAgent.CommandHandlingResult(is_handled = True, reply = message)

    @classmethod
    def __remove_attachment_placeholder_content(cls, message: AIMessage) -> None:
        content = message.content
        if isinstance(content, str):
            message.content = cls.__remove_attachment_placeholder_lines(content)
            return
        if isinstance(content, list):
            cleaned_content = []
            for block in content:
                if isinstance(block, str):
                    cleaned_block = cls.__remove_attachment_placeholder_lines(block)
                    if cleaned_block:
                        cleaned_content.append(cleaned_block)
                elif isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                    cleaned_block = {
                        **block,
                        "text": cls.__remove_attachment_placeholder_lines(block["text"]),
                    }
                    if cleaned_block["text"]:
                        cleaned_content.append(cleaned_block)
                else:
                    cleaned_content.append(block)
            message.content = cleaned_content

    @staticmethod
    def __remove_attachment_placeholder_lines(text: str) -> str:
        paragraphs = []
        for paragraph in text.split("\n\n"):
            lines = [
                line
                for line in paragraph.split("\n")
                if not ATTACHMENT_PLACEHOLDER_REGEX.search(line)
            ]
            cleaned_paragraph = "\n".join(lines).strip()
            if cleaned_paragraph:
                paragraphs.append(cleaned_paragraph)
        return "\n\n".join(paragraphs)

    def __is_dispatchable(self) -> bool:
        has_content = bool(self.__trigger_message_text.strip())
        agent_user = resolve_agent_user(self.__di.context.origin.chat_type)
        initiator_handle = resolve_external_handle(self.__di.context.initiator, self.__di.context.origin.chat_type)
        agent_handle = resolve_external_handle(agent_user, self.__di.context.origin.chat_type)
        is_not_recursive = initiator_handle != agent_handle
        return has_content and is_not_recursive

    def should_reply(self) -> bool:
        if self.__di.context.origin.reply_chance_percent == 100:
            should_reply_at_random = True
        elif self.__di.context.origin.reply_chance_percent == 0:
            should_reply_at_random = False
        else:
            should_reply_at_random = random.randint(0, 100) <= self.__di.context.origin.reply_chance_percent
        should_reply = (
            self.__di.context.origin.is_private
            or self.__explicitly_addressed
            or should_reply_at_random
        )
        log.d(
            f"Reply decision: {'REPLYING' if should_reply else 'NOT REPLYING'}. Conditions:\n"
            f"  · is_private_chat       = {self.__di.context.origin.is_private}\n"
            f"  · explicitly_addressed  = {self.__explicitly_addressed}\n"
            f"  · reply_at_random       = {should_reply_at_random}\n"
            f"  · reply_chance          = {self.__di.context.origin.reply_chance_percent}%",
        )
        return should_reply
