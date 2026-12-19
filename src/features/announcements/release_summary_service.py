from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from db.model.chat_config import ChatConfigDB
from di.di import DI
from features.accounting.usage.decorators.chat_model_usage_tracking_decorator import ChatModelUsageTrackingDecorator
from features.chat.config.chat_config import ChatConfig
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.integrations import prompt_resolvers
from util import log
from util.functions import parse_ai_message_content


class ReleaseSummaryService:

    TOOL_TYPE: ToolType = ToolType.copywriting

    __llm_input: list[BaseMessage]
    __copywriter: ChatModelUsageTrackingDecorator

    def __init__(
        self,
        raw_notes: str,
        target_chat: ChatConfig | None,
        configured_tool: ConfiguredTool,
        di: DI,
        existing_pr_body: str | None = None,
    ):
        chat_type = target_chat.chat_type if target_chat else ChatConfigDB.ChatType.github
        normalized_pr_body = existing_pr_body.strip() if existing_pr_body else ""
        include_existing_pr_body = bool(normalized_pr_body and target_chat is None)
        system_prompt = prompt_resolvers.copywriting_new_release_version(chat_type, target_chat, include_existing_pr_body)
        human_input = (
            f"# New release changes\n\n{raw_notes}\n\n# Existing PR description\n\n{normalized_pr_body}"
            if include_existing_pr_body else raw_notes
        )
        self.__llm_input = []
        self.__llm_input.append(SystemMessage(system_prompt))
        self.__llm_input.append(HumanMessage(human_input))
        self.__copywriter = di.chat_langchain_model(configured_tool)

    def execute(self) -> AIMessage:
        log.t(f"Starting release summarizer for {str(self.__llm_input[-1].content).replace('\n', ' \\n ')}")
        try:
            response = self.__copywriter.invoke(self.__llm_input)
            content = parse_ai_message_content(response)
            log.d(f"Finished summarizing, summary size is {len(content)} characters")
            return response.model_copy(update = {"content": content})
        except Exception as e:
            log.e("Release summarization failed", e)
            raise e
