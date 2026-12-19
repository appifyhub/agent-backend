# ruff: noqa: E501

import functools
import inspect
import json
import re
from datetime import datetime, timedelta
from typing import Any, Callable

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import tool

from db.model.user import UserDB
from di.di import DI
from features.chat.chat_agent import ChatAgent
from features.chat.chat_attachment_processor import ChatAttachmentProcessor
from features.chat.dev_announcements_service import DevAnnouncementsService
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.intelligence_presets import default_tool_for
from features.images.smart_image_generator import SmartImageGenerator
from features.integrations.integrations import add_messaging_frequency_warning, resolve_private_chat_id
from features.social_cards.social_card_models import SocialCardMode
from features.social_cards.social_card_orchestrator import SocialCardOrchestrator
from features.support.user_support_service import UserSupportService
from features.tools_cache.tools_cache import ToolsCache
from features.videos.smart_video_generator import SmartVideoGenerator
from features.web_browsing.ai_web_search import AIWebSearch
from util import log
from util.config import config
from util.error_codes import (
    EXTERNAL_EMPTY_RESPONSE,
    INVALID_ASSET_AMOUNT,
    INVALID_SOCIAL_CARD_MODE,
    PROFILE_CONNECT_FAILED,
)
from util.errors import ExternalServiceError, InternalError, ServiceError, ValidationError

TOOL_TRUNCATE_LENGTH = 8192  # to save some tokens
_SENSITIVE_TOOLS = frozenset({"transfer_credits_to_user", "connect_profiles"})
_DEVELOPER_ONLY_TOOLS = frozenset({"announce_maintenance_or_news", "deliver_message"})
_PENDING_INTENT_PREFIX = "pending-intent"
_PENDING_INTENT_TTL = timedelta(minutes = 5)


def analyze_attachments(
    di: DI,
    attachment_ids: str | None = None,
    urls: str | None = None,
    context: str | None = None,
) -> str:
    """
    Analyzes the contents of the given media sources (chat attachments and/or external URLs). Images are analyzed using vision, audio is transcribed, and documents are searched. To generate an image using supplied images as references, use generate_image instead.

    Args:
        attachment_ids: [optional] A comma-separated list of verbatim, unique 📎 attachment IDs to analyze (located in each message); include any dashes, underscores or other symbols; these IDs are not to be cleaned or truncated
        urls: [optional] A comma-separated list of external media URLs (starting with http:// or https://) to analyze; at least one of attachment_ids or urls must be provided
        context: [optional] Additional analysis context or guidance, e.g. the user's message/question/caption, if available
    """
    try:
        attachment_ids_list = [id.strip() for id in attachment_ids.split(",") if id.strip()] if attachment_ids else []
        raw_urls_list = [url.strip() for url in urls.split(",") if url.strip()] if urls else []
        analyzer = di.chat_attachment_processor(context, attachment_ids_list, raw_urls_list or None)
        result = analyzer.execute()
        if result == ChatAttachmentProcessor.Result.failed:
            raise ExternalServiceError("Failed to resolve attachments", EXTERNAL_EMPTY_RESPONSE)
        return json.dumps({"result": result.value, "attachments": analyzer.result})
    except Exception as e:
        return __error(e)


def generate_image(
    di: DI,
    prompt: str,
    attachment_ids: str | None = None,
    urls: str | None = None,
    aspect_ratio: str | None = None,
    size: str | None = None,
) -> str:
    """
    Generates a new image from text, optionally using one or more reference images.

    Args:
        prompt: [mandatory] The user's description or prompt for the generated image
        attachment_ids: [optional] A comma-separated list of verbatim, unique 📎 attachment IDs that should influence the generated image; include any dashes, underscores or other symbols; these IDs are not to be cleaned or truncated
        urls: [optional] A comma-separated list of external image URLs (starting with http:// or https://) that should influence the generated image
        aspect_ratio: [optional] The desired image's aspect ratio. Valid options: 1:1, 2:3, 3:2, 3:4, 4:3, 16:9, 9:16, match_input_image. If not explicitly requested, don't send
        size: [optional] The desired image size/resolution. Valid options: 1K, 2K, 4K. If not explicitly requested, don't send
    """
    try:
        attachment_ids_list = [id.strip() for id in attachment_ids.split(",") if id.strip()] if attachment_ids else []
        raw_urls_list = [url.strip() for url in urls.split(",") if url.strip()] if urls else []
        log.d(f"LLM requested to generate an image in aspect ratio {aspect_ratio}")
        copywriter_tool = di.tool_choice_resolver.require_tool(
            SmartImageGenerator.COPYWRITER_TOOL_TYPE,
            default_tool_for(SmartImageGenerator.COPYWRITER_TOOL_TYPE),
        )
        image_gen_tool = di.tool_choice_resolver.require_tool(
            SmartImageGenerator.IMAGE_GEN_TOOL_TYPE,
            default_tool_for(SmartImageGenerator.IMAGE_GEN_TOOL_TYPE),
        )
        details = di.smart_image_generator(
            raw_prompt = prompt,
            attachment_ids = attachment_ids_list,
            urls = raw_urls_list,
            configured_copywriter_tool = copywriter_tool,
            configured_image_gen_tool = image_gen_tool,
            aspect_ratio = aspect_ratio,
            output_size = size,
        ).execute()
        return __success({
            **details,
            "next_step": "Tell the partner that image generation started and it will be sent once ready",
        })
    except Exception as e:
        return __error(e)


def generate_video(
    di: DI,
    prompt: str,
    attachment_ids: str | None = None,
    urls: str | None = None,
    duration: str | None = None,
    aspect_ratio: str | None = None,
    size: str | None = None,
) -> str:
    """
    Generates a new video from text, optionally using one or more reference images.

    Args:
        prompt: [mandatory] The user's description or prompt for the generated video
        attachment_ids: [optional] A comma-separated list of verbatim, unique 📎 attachment IDs that need to be processed (located in each message); include any dashes, underscores or other symbols; these IDs are not to be cleaned or truncated
        urls: [optional] A comma-separated list of external media URLs (starting with http:// or https://) to process
        duration: [optional] The desired video duration. Valid options: short, medium, long. If not explicitly requested, don't send
        aspect_ratio: [optional] The desired video aspect ratio. Valid options: 1:1, 2:3, 3:2, 3:4, 4:3, 16:9, 9:16, 21:9, match_input_image. If not explicitly requested, don't send
        size: [optional] The desired video size/resolution. Valid options: 1K, 2K, 4K. If not explicitly requested, don't send
    """
    try:
        attachment_ids = [id.strip() for id in attachment_ids.split(",") if id.strip()] if attachment_ids else []
        raw_urls = [url.strip() for url in urls.split(",") if url.strip()] if urls else []
        copywriter_tool = di.tool_choice_resolver.require_tool(
            SmartVideoGenerator.COPYWRITER_TOOL_TYPE,
            default_tool_for(SmartVideoGenerator.COPYWRITER_TOOL_TYPE),
        )
        video_gen_tool = di.tool_choice_resolver.require_tool(
            SmartVideoGenerator.VIDEO_GEN_TOOL_TYPE,
            default_tool_for(SmartVideoGenerator.VIDEO_GEN_TOOL_TYPE),
        )
        details = di.smart_video_generator(
            raw_prompt = prompt,
            attachment_ids = attachment_ids,
            urls = raw_urls,
            configured_copywriter_tool = copywriter_tool,
            configured_video_gen_tool = video_gen_tool,
            duration = duration,
            aspect_ratio = aspect_ratio,
            output_size = size,
        ).execute()
        return __success({
            **details,
            "next_step": "Tell the partner that video generation started and it will be sent once ready",
        })
    except Exception as e:
        return __error(e)


def fetch_web_content(di: DI, url: str, offset: str | None = None) -> str:
    """
    Fetches the text content from the given web page URL, including Twitter / X posts.
    For long pages, use the 'offset' parameter to paginate through the content.

    Args:
        url: [mandatory] A valid URL of the web page, starting with 'http://' or 'https://' provided in the text
        offset: [optional] Character offset to start reading from (for paginating long content); returned in previous responses as 'next_offset'
    """
    try:
        fetcher = di.web_fetcher(url, auto_fetch_html = True)
        html = str(fetcher.html)
        text = di.html_content_cleaner(html).clean_up()
        start = int(offset) if offset else 0
        chunk = text[start:start + TOOL_TRUNCATE_LENGTH]
        has_more = start + TOOL_TRUNCATE_LENGTH < len(text)
        response: dict[str, Any] = {"content": chunk}
        if has_more:
            response["next_offset"] = str(start + TOOL_TRUNCATE_LENGTH)
            response["total_length"] = len(text)
        if re.search(r"!\[.*?]\(https?://", text):
            response["next_step"] = "Media URLs found on this page can be passed to other tools that accept URLs for further processing"
        return __success(response)
    except Exception as e:
        return __error(e)


def get_asset_price(
    di: DI,
    asset: str,
    currency: str,
    asset_type: str | None = None,
    force: bool = False,
    amount: str | None = None,
) -> str:
    """
    Fetches the price of a fiat currency, cryptocurrency, or stock in another currency.

    Args:
        asset: [mandatory] The fiat, cryptocurrency, or stock marker, e.g. 'DHER' or exchange-qualified 'DHER:XETR'
        currency: [mandatory] The fiat or cryptocurrency code in which to return the price
        asset_type: [optional] One of 'fiat', 'crypto', or 'stock'
        force: [optional] Bypass cached prices, to use only when the user explicitly asks for refreshed data
        amount: [optional] The asset amount to price; not sending this will assume 1.0
    """
    try:
        try:
            numeric_amount = float(amount) if amount else 1.0
        except (TypeError, ValueError) as e:
            raise ValidationError("Asset amount must be numeric", INVALID_ASSET_AMOUNT) from e

        result = di.asset_price_service.execute(
            asset = asset,
            currency = currency,
            asset_type = asset_type,
            amount = numeric_amount,
            force = force,
        )
        return __success({"asset_price": result.as_dict()})
    except Exception as e:
        return __error(e)


def set_up_asset_price_alert(di: DI, asset: str, currency: str, threshold_percent: int, asset_type: str | None = None) -> str:
    """
    Sets up a price alert at the given threshold for a fiat currency, cryptocurrency, or stock.

    Args:
        asset: [mandatory] The fiat, cryptocurrency, or stock marker, e.g. 'DHER' or exchange-qualified 'DHER:XETR'
        currency: [mandatory] The fiat or cryptocurrency code in which to return the price
        threshold_percent: [mandatory] The trigger threshold, in percent [0-100], that triggers the price alert
        asset_type: [optional] One of 'fiat', 'crypto', or 'stock'
    """
    try:
        service = di.asset_alert_service(target_chat_id = di.target.chat.chat_id.hex)
        alert = service.create_alert(asset, currency, threshold_percent, asset_type)
        response_data: dict[str, Any] = {"created_alert_data": alert.model_dump(mode = "json")}
        add_messaging_frequency_warning(response_data, di.target.chat.chat_type)
        return __success(response_data)
    except Exception as e:
        return __error(e)


def remove_asset_price_alert(di: DI, asset: str, currency: str, asset_type: str | None = None) -> str:
    """
    Deletes the price alert for the given fiat currency, cryptocurrency, or stock.

    Args:
        asset: [mandatory] The fiat, cryptocurrency, or stock marker, e.g. 'DHER' or exchange-qualified 'DHER:XETR'
        currency: [mandatory] The fiat or cryptocurrency code in which to return the price
        asset_type: [optional] One of 'fiat', 'crypto', or 'stock'
    """
    try:
        service = di.asset_alert_service(target_chat_id = di.target.chat.chat_id.hex)
        alert = service.delete_alert(asset, currency, asset_type)
        deleted_alert_data = alert.model_dump(mode = "json") if alert else None
        return __success({"deleted_alert_data": deleted_alert_data})
    except Exception as e:
        return __error(e)


def list_asset_price_alerts(di: DI) -> str:
    """
    Lists all price alerts.

    Args:
        None.
    """
    try:
        service = di.asset_alert_service(target_chat_id = di.target.chat.chat_id.hex)
        alerts = service.get_active_alerts()
        return __success({"alerts": [alert.model_dump(mode = "json") for alert in alerts]})
    except Exception as e:
        return __error(e)


def ai_web_search(di: DI, search_query: str) -> str:
    """
    Searches the web for the given query, and responds using AI. To be used any time there's missing information or upon user request.

    Args:
        search_query: [mandatory] The user's search query, in English
    """
    try:
        configured_tool = di.tool_choice_resolver.require_tool(AIWebSearch.TOOL_TYPE, default_tool_for(AIWebSearch.TOOL_TYPE))
        search = di.ai_web_search(search_query, configured_tool)
        result = search.execute()
        if not result.content:
            raise ExternalServiceError("Answer not received", EXTERNAL_EMPTY_RESPONSE)
        return __success({"content": result.content})
    except Exception as e:
        return __error(e)


def announce_maintenance_or_news(di: DI, raw_announcement: str) -> str:
    """
    [Developers-only] Announces a maintenance or news message from developers to all chats.

    Args:
        raw_announcement: [mandatory] The raw announcement message to send to all chats
    """
    try:
        configured_tool = di.tool_choice_resolver.require_tool(
            DevAnnouncementsService.TOOL_TYPE,
            default_tool_for(DevAnnouncementsService.TOOL_TYPE),
        )
        results = di.dev_announcements_service(raw_announcement, None, configured_tool).execute()
        return __success(
            {
                "summary": results,
                "next_step": "Report these summary numbers back to the developer-user",
            },
        )
    except Exception as e:
        return __error(e)


def deliver_message(di: DI, message: str, target_handle: str) -> str:
    """
    [Developers-only] Delivers a personalized message from developers to a specific user.

    Args:
        message: [mandatory] The message to deliver to the target user
        target_handle: [mandatory] The full social handle (e.g. username, phone, email) of the target user to send the message to, without '@' or '+'
    """
    try:
        configured_tool = di.tool_choice_resolver.require_tool(
            DevAnnouncementsService.TOOL_TYPE,
            default_tool_for(DevAnnouncementsService.TOOL_TYPE),
        )
        results = di.dev_announcements_service(message, target_handle, configured_tool).execute()
        return __success(
            {
                "summary": results,
                "next_step": "Report these summary numbers back to the developer-user",
            },
        )
    except Exception as e:
        return __error(e)


def request_feature_bug_or_support(
    di: DI,
    user_request_details: str,
    request_type: str | None = None,
    include_full_name: bool = False,
    include_platform_handle: bool = False,
    author_github_username: str | None = None,
) -> str:
    """
    Allows the user to request a feature, report a bug, or ask for support. As a result, a GitHub issue is created.
    Conversing with the user helps gather more details (based on this function's arguments).
    This function must be explicitly called once the user is ready to submit the request.

    Args:
        user_request_details: [mandatory] The raw text of the user's request, bug report, or support question
        include_full_name: [mandatory] Whether to include the user's full name in the GitHub issue
        include_platform_handle: [mandatory] Whether to include the current platform's handle in the GitHub issue (username, phone, email)
        request_type: [optional] The type of the request: [ 'feature', 'bug', 'request' ]
        author_github_username: [optional] The GitHub username of the author, if available and shared
    """
    try:
        configured_tool = di.tool_choice_resolver.require_tool(
            UserSupportService.TOOL_TYPE,
            default_tool_for(UserSupportService.TOOL_TYPE),
        )
        service = di.user_support_service(
            user_request_details, author_github_username,
            include_platform_handle, include_full_name,
            request_type, configured_tool,
        )
        issue_url = service.execute()
        return __success(
            {
                "github_issue_url": issue_url,
                "next_step": "Report this link back to the partner",
            },
        )
    except Exception as e:
        return __error(e)


def configure_settings(
    di: DI,
    raw_settings_type: str,
) -> str:
    """
    Launches the configuration screen with various profile and payment settings, credits, API tokens/keys, chat's settings,
    language, response rate, release notifications, model options, etc. Intelligence settings should be the default page.
    The user will probably not know which settings page they need, so they must either be chosen for, or asked.

    Args:
        raw_settings_type: [mandatory] The type of settings the user wants: [ 'intelligence', 'user', 'chat' ]
    """
    try:
        settings_link = di.settings_controller.create_settings_link(raw_settings_type).settings_link
        platform_private_chat_id = resolve_private_chat_id(di.context.initiator, di.context.origin.chat_type)
        if not platform_private_chat_id:
            return __error("Author has no private chat with the agent; cannot send settings link")
        target_chat = di.chat_config_service.require_platform_chat(platform_private_chat_id, di.context.origin.chat_type)
        delivery_di = di.with_target(chat = target_chat)
        delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, settings_link)
        if di.context.origin.is_private:
            return __success({"next_step": "Notify the user to click on the settings link above"})
        else:
            return __success({"next_step": "Notify the user that the link was sent to their private chat"})
    except Exception as e:
        return __error(e)


def read_help_and_features(
    di: DI,
) -> str:
    """
    Launches the help screen. This allows the user to understand more about the service, how to use it,
    look for help or FAQ, as well as check the details of the many features available in the service.
    This does not allow the user to request support or report issues - use another tool for that.

    Args:
        None.
    """
    try:
        help_link = di.settings_controller.create_help_link()
        platform_private_chat_id = resolve_private_chat_id(di.context.initiator, di.context.origin.chat_type)
        if not platform_private_chat_id:
            return __error("Author has no private chat with the agent; cannot send settings link")
        target_chat = di.chat_config_service.require_platform_chat(platform_private_chat_id, di.context.origin.chat_type)
        delivery_di = di.with_target(chat = target_chat)
        delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, help_link)
        return __success({"next_step": "Notify the user that the link was sent to their private chat"})
    except Exception as e:
        return __error(e)


def get_version(di: DI) -> str:
    """
    Checks the current version of the agent (the latest version available to the users).
    """
    try:
        log.t(f"Getting version for chat '{di.context.origin.chat_id.hex}'")
        configured_tool = di.tool_choice_resolver.require_tool(ChatAgent.TOOL_TYPE, default_tool_for(ChatAgent.TOOL_TYPE))
        return __success(
            {
                "service_version": f"v{config.version}",
                "chat_agent_version": f"{configured_tool.definition.name} from {configured_tool.definition.provider.name}",
                "next_step": "Notify the user of the current (latest) version",
            },
        )
    except Exception as e:
        return __error(e)


def connect_profiles(di: DI, connect_key: str) -> str:
    """
    Connects the current user profile with another profile using a connect key. This allows users to
    (for example) merge their Telegram and WhatsApp accounts into a single unified profile, or merge
    any other two profiles together — provided they have the other profile's connect key. The connect
    key is usually a 12-character code in the format XXXX-XXXX-XXXX that can be obtained from the
    settings page of any profile. The user must provide this key to connect their profiles together.

    Args:
        connect_key: [mandatory] The connect key from the other profile that you want to connect with
    """
    try:
        result = di.profile_connect_service.connect_profiles(di.context.initiator, connect_key)
        if result.status == di.profile_connect_service.Status.failure:
            raise InternalError(result.message, PROFILE_CONNECT_FAILED)
        return __success({"status": "success", "message": result.message})
    except Exception as e:
        return __error(e)


def check_usage_and_balance(di: DI) -> str:
    """
    Checks the user's usage model, credit balance, and the last 5 usage records.

    Args:
        None.
    """
    try:
        if di.context.initiator.has_any_api_key() and di.context.initiator.credit_balance > 0:
            usage_model = "API keys and credits"
        elif di.context.initiator.has_any_api_key():
            usage_model = "API keys only"
        else:
            usage_model = "Credits only"
        records = di.usage_record_repo.get_by_user(di.context.initiator.id, limit = 5)
        recent_usage = [
            {
                "tool": record.tool.name,
                "purpose": record.tool_purpose.value,
                "cost_credits": record.total_cost_credits,
                "timestamp": record.timestamp.isoformat(),
            }
            for record in records
        ]
        return __success({
            "usage_model": usage_model,
            "credit_balance": di.context.initiator.credit_balance,
            "recent_usage": recent_usage,
            "next_step": "Offer to the user to open settings and inspect usage in detail",
        })
    except Exception as e:
        return __error(e)


def transfer_credits_to_user(
    di: DI,
    recipient_handle: str,
    amount: str,
    note: str | None = None,
) -> str:
    """
    Transfers credits from the current user to another user on the same platform.

    Args:
        recipient_handle: [mandatory] The recipient's platform handle (username or phone number), without '@' or '+'
        amount: [mandatory] The amount of credits to transfer (minimum 1.0)
        note: [optional] An optional note or reason for the transfer
    """
    try:
        di.credit_transfer_service.transfer_credits(
            sender_id = di.context.initiator.id,
            recipient_handle = recipient_handle,
            chat_type = di.context.origin.chat_type,
            amount = float(amount),
            note = note,
        )
        return __success({
            "next_step": "Offer to the user to open settings and inspect usage in detail",
        })
    except Exception as e:
        return __error(e)


def render_social_post(di: DI, url: str, mode: str | None = None) -> str:
    """
    Renders a social network post into a styled, shareable image or video card.
    Supports only X/Twitter links for now.

    Args:
        url: [mandatory] The URL of the social media post to render, starting with 'http://' or 'https://'
        mode: [optional] Output preference: 'image' or 'video'; if omitted, defaults to post contents; on video failure, defaults to image
    """
    try:
        try:
            requested_mode = SocialCardMode(mode) if mode is not None else None
        except ValueError as e:
            raise ValidationError("Social-card mode must be 'image' or 'video'", INVALID_SOCIAL_CARD_MODE) from e
        social_api_tools: list[ConfiguredTool] = []
        for provider_class in di.social_post_provider_classes():
            api_tool = di.tool_choice_resolver.get_tool(provider_class.tool_type, default_tool_for(provider_class.tool_type))
            if api_tool:
                social_api_tools.append(api_tool)
        vision_tool = di.tool_choice_resolver.require_tool(
            SocialCardOrchestrator.VISION_TOOL_TYPE,
            default_tool_for(SocialCardOrchestrator.VISION_TOOL_TYPE),
        )
        result = di.social_card_orchestrator(social_api_tools, vision_tool).execute(url, requested_mode)
        if result.mode == SocialCardMode.VIDEO:
            di.platform_bot_sdk().smart_send_video(di.target.chat, result.public_url)
        elif result.mode == SocialCardMode.IMAGE:
            di.platform_bot_sdk().smart_send_photo(
                target_chat = di.target.chat,
                photo_url = result.public_url,
                thumbnail = result.public_url,
            )
        else:
            raise ValidationError(f"Social-card output was '{result.mode}'", INVALID_SOCIAL_CARD_MODE)
        return __success({"next_step": "Confirm to the user that the card has been rendered and sent"})
    except Exception as e:
        return __error(e)


# === Helper functions ===


def __success(content: dict[str, Any] | str) -> str:
    if isinstance(content, str):
        log.t(f"Tool call succeeded: {content}")
        return json.dumps({"result": "Success", "information": content})
    else:
        log.t(f"Tool call succeeded: {str(content)}")
        return json.dumps({"result": "Success", **content})


def __error(message: str | Exception) -> str:
    if isinstance(message, ServiceError):
        log.e(message.to_log_string())
        return json.dumps(message.to_llm_dict())
    if isinstance(message, str):
        log.e(f"Tool call failed: {message}")
        return json.dumps({"result": "Error", "information": f"Tool call failed: {message}"})
    log.e("Tool call failed", message)
    return json.dumps({"result": "Error", "information": f"Tool call failed: {message}"})


def _describe_sensitive_action(tool_name: str, args: dict) -> str:
    if tool_name == "transfer_credits_to_user":
        recipient = args.get("recipient_handle", "?")
        amount = args.get("amount", "?")
        note = args.get("note")
        note_part = f' with note: "{note}"' if note else ""
        return f"Do you want to send {amount} credits to @{recipient}{note_part}?"
    if tool_name == "connect_profiles":
        return "Do you want to connect your profiles using the provided key?"
    return "Do you want to proceed with this action?"

# === Tool Bindings ===


ALL_LLM_TOOLS: dict[str, Callable[..., str]] = {
    "fetch_web_content": fetch_web_content,
    "analyze_attachments": analyze_attachments,
    "get_asset_price": get_asset_price,
    "set_up_asset_price_alert": set_up_asset_price_alert,
    "remove_asset_price_alert": remove_asset_price_alert,
    "list_asset_price_alerts": list_asset_price_alerts,
    "generate_image": generate_image,
    "generate_video": generate_video,
    "ai_web_search": ai_web_search,
    "announce_maintenance_or_news": announce_maintenance_or_news,
    "deliver_message": deliver_message,
    "request_feature_bug_or_support": request_feature_bug_or_support,
    "configure_settings": configure_settings,
    "read_help_and_features": read_help_and_features,
    "get_version": get_version,
    "connect_profiles": connect_profiles,
    "check_usage_and_balance": check_usage_and_balance,
    "transfer_credits_to_user": transfer_credits_to_user,
    "render_social_post": render_social_post,
}


class LLMToolLibrary:

    _di: DI
    _impls: dict[str, Callable[..., str]]
    _wrapped_tools: dict[str, Any]

    def __init__(self, di: DI):
        self._di = di
        self._impls = {}
        self._wrapped_tools = {}
        is_developer = di.context.initiator.group >= UserDB.Group.developer
        for name, func in ALL_LLM_TOOLS.items():
            if name in _DEVELOPER_ONLY_TOOLS and not is_developer:
                continue
            wrapped = self._wrap_with_di(func)
            self._impls[name] = wrapped
            self._wrapped_tools[name] = tool(wrapped)

    def _wrap_with_di(self, func: Callable[..., str]) -> Callable[..., str]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            return func(self._di, *args, **kwargs)

        # Clean the signature so DI is hidden from the LLM
        orig_sig = inspect.signature(func)
        params = list(orig_sig.parameters.values())[1:]
        cleaned_sig = orig_sig.replace(parameters = params)
        try:
            wrapper.__signature__ = cleaned_sig  # type: ignore[attr-defined]
        except Exception:
            pass
        return wrapper

    def bind_tools(self, llm_base: BaseChatModel) -> Runnable[LanguageModelInput, BaseMessage]:
        return llm_base.bind_tools(list(self._wrapped_tools.values()))

    def invoke(self, tool_name: str, args: object) -> str | None:
        impl = self._impls.get(tool_name)
        if impl is None:
            log.w(f"Tool {tool_name} not found for invocation")
            return None
        if tool_name in _SENSITIVE_TOOLS:
            normalized = json.dumps(args, sort_keys = True) if isinstance(args, dict) else str(args)
            cache_key = ToolsCache.create_key(_PENDING_INTENT_PREFIX, f"{self._di.context.origin.chat_id}|{self._di.context.initiator.id}|{tool_name}")
            pending = self._di.tools_cache_repo.get(cache_key)
            if pending and not pending.is_expired() and pending.value == normalized:
                self._di.tools_cache_repo.delete(cache_key)
            else:
                self._di.tools_cache_repo.save(ToolsCache(key = cache_key, value = normalized, expires_at = datetime.now() + _PENDING_INTENT_TTL))
                description = _describe_sensitive_action(tool_name, args if isinstance(args, dict) else {})
                return json.dumps({
                    "result": "Pending",
                    "information": f"This action requires explicit user confirmation before proceeding. Ask the user directly: {description}",
                })
        if isinstance(args, dict):
            return impl(**args)
        return impl(args)

    @property
    def tool_names(self) -> list[str]:
        return list(self._wrapped_tools.keys())
