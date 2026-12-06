from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langchain_perplexity import ChatPerplexity
from langchain_xai import ChatXAI

from features.chat.membership.chat_membership import ChatMembership
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ExternalTool, ToolType
from features.external_tools.external_tool_library import (
    CLAUDE_5_2_FABLE,
    CLAUDE_5_5_HAIKU,
    CLAUDE_5_5_OPUS,
    CLAUDE_5_5_SONNET,
    GEMINI_3_5_FLASH_LITE,
    GEMINI_3_8_FLASH,
    GEMINI_4_CARBON,
    GEMINI_4_HYDROGEN,
    GEMINI_4_NEON,
    GPT_6_1_TERRA,
    GPT_6_2_ASTRA,
    GPT_6_2_SOL,
    GPT_6_LUNA,
    SONAR,
)
from features.external_tools.external_tool_provider_library import (
    ANTHROPIC,
    GOOGLE_AI,
    OPEN_AI,
    PERPLEXITY,
    XAI,
)
from util.config import config
from util.error_codes import UNSUPPORTED_PROVIDER
from util.errors import ConfigurationError

NO_TEMPERATURE_MODELS = {
    CLAUDE_5_2_FABLE.id,
    CLAUDE_5_5_HAIKU.id,
    CLAUDE_5_5_OPUS.id,
    CLAUDE_5_5_SONNET.id,
    GEMINI_3_5_FLASH_LITE.id,
    GEMINI_3_8_FLASH.id,
    GEMINI_4_CARBON.id,
    GEMINI_4_HYDROGEN.id,
    GEMINI_4_NEON.id,
    GPT_6_2_SOL.id,
    GPT_6_2_ASTRA.id,
    SONAR.id,
}

NO_REASONING_MODELS = {
    GPT_6_1_TERRA.id,
    GPT_6_LUNA.id,
}

LOW_REASONING_MODELS = {
    GPT_6_2_SOL.id,
    GPT_6_2_ASTRA.id,
}


def create(configured_tool: ConfiguredTool, membership: ChatMembership | None = None) -> BaseChatModel:
    definition = configured_tool.definition
    purpose = configured_tool.purpose
    limit = membership.max_output_tokens if membership is not None else config.default_max_output_tokens
    max_tokens = int(limit * purpose.output_token_multiplier)

    temperature = __normalize_temperature(purpose.temperature_percent, definition)
    model_args = {
        "model": definition.id,
        "max_tokens": max_tokens,
        "timeout": __get_timeout(purpose, definition),
        "max_retries": config.web_retries,
        "api_key": configured_tool.token,
    }
    if temperature is not None:
        model_args["temperature"] = temperature
    if definition.id in NO_REASONING_MODELS:
        model_args["reasoning_effort"] = "none"
    elif definition.id in LOW_REASONING_MODELS:
        model_args["reasoning_effort"] = "low"

    match definition.provider.id:
        case OPEN_AI.id:
            return ChatOpenAI(**model_args)
        case ANTHROPIC.id:
            return ChatAnthropic(**model_args)
        case PERPLEXITY.id:
            model_args["use_responses_api"] = True
            return ChatPerplexity(**model_args)
        case GOOGLE_AI.id:
            return ChatGoogleGenerativeAI(**model_args)
        case XAI.id:
            return ChatXAI(**model_args)
    raise ConfigurationError(f"{definition.provider.name}/{definition.name} does not support LLMs", UNSUPPORTED_PROVIDER)


def __normalize_temperature(temperature_percent: float, tool: ExternalTool) -> float | None:
    if tool.id in NO_TEMPERATURE_MODELS:
        return None
    match tool.provider.id:
        case OPEN_AI.id:
            return temperature_percent * 2
        case ANTHROPIC.id:
            return temperature_percent * 1
        case GOOGLE_AI.id:
            return temperature_percent * 2
        case XAI.id:
            return temperature_percent * 2
    raise ConfigurationError(f"{tool.provider.name}/{tool.provider.id} does not support temperature", UNSUPPORTED_PROVIDER)


def __get_timeout(tool_type: ToolType, tool: ExternalTool) -> float:
    match tool_type:
        case ToolType.chat:
            if ToolType.reasoning in tool.types:
                return float(config.web_timeout_s) * 3
            return float(config.web_timeout_s)
        case ToolType.reasoning:
            return float(config.web_timeout_s) * 3
        case ToolType.copywriting:
            return float(config.web_timeout_s)
        case ToolType.vision:
            return float(config.web_timeout_s) * 2
        case ToolType.search:
            return float(config.web_timeout_s) * 3
    raise ConfigurationError(f"{tool_type} does not support text timeouts", UNSUPPORTED_PROVIDER)
