from dataclasses import replace
from threading import BoundedSemaphore, Thread

from langchain_core.messages import HumanMessage, SystemMessage

from di.di import DI
from features.accounting.usage.decorators.chat_model_usage_tracking_decorator import ChatModelUsageTrackingDecorator
from features.announcements.sys_announcements_service import SysAnnouncementsService
from features.chat.attachment.chat_attachment import ChatAttachment
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.external_tools.intelligence_presets import default_tool_for
from features.integrations import prompt_resolvers
from features.videos.video_api_utils import UnifiedVideoParameters, map_to_model_parameters
from util import log
from util.error_codes import MISSING_CONTENT, VIDEO_GENERATION_FAILED
from util.errors import ExternalServiceError, ServiceError, ValidationError
from util.functions import parse_ai_message_content

VIDEO_GENERATION_SLOTS = BoundedSemaphore(16)


class SmartVideoGenerator:

    COPYWRITER_TOOL_TYPE: ToolType = ToolType.copywriting
    VIDEO_GEN_TOOL_TYPE: ToolType = ToolType.videos_gen

    __raw_prompt: str
    __all_attachments: list[ChatAttachment]
    __copywriter: ChatModelUsageTrackingDecorator
    __video_gen_tool: ConfiguredTool
    __duration: str | None
    __aspect_ratio: str | None
    __output_size: str | None
    __di: DI

    def __init__(
        self,
        raw_prompt: str,
        attachment_ids: list[str],
        urls: list[str],
        configured_copywriter_tool: ConfiguredTool,
        configured_video_gen_tool: ConfiguredTool,
        di: DI,
        duration: str | None = None,
        aspect_ratio: str | None = None,
        output_size: str | None = None,
    ):
        self.__copywriter = di.chat_langchain_model(configured_copywriter_tool)
        self.__video_gen_tool = configured_video_gen_tool
        self.__duration = duration
        self.__aspect_ratio = aspect_ratio
        self.__output_size = output_size
        self.__di = di
        self.__raw_prompt = raw_prompt.strip()
        if not self.__raw_prompt:
            raise ValidationError("Video prompt cannot be empty", MISSING_CONTENT)
        self.__all_attachments = []
        if attachment_ids or urls:
            self.__all_attachments = di.chat_attachment_service.resolve_image_attachments(attachment_ids, urls)

    def execute(self) -> dict[str, str | int]:
        # first, we prepare the model parameters
        max_user_images = self.__video_gen_tool.definition.max_input_images
        attachments = self.__all_attachments[:max_user_images]
        attachment_urls = [
            self.__di.chat_attachment_service.create_public_url(attachment).url
            for attachment in attachments
        ]
        parameters = map_to_model_parameters(
            tool = self.__video_gen_tool.definition,
            prompt = self.__raw_prompt,
            duration = self.__duration,
            aspect_ratio = self.__aspect_ratio,
            output_size = self.__output_size,
            reference_image_urls = attachment_urls,
        )

        # then, we check if the cost will allow us to proceed with the generation
        self.__di.spending_service.validate_pre_flight(
            self.__video_gen_tool,
            output_video_size = parameters.size,
            output_video_duration_seconds = parameters.duration,
        )

        # we also need to upscale the raw prompt to ensure best results
        log.t("Starting video prompt upscaling")
        system_prompt = prompt_resolvers.copywriting_video_screenwriter(self.__di.context.origin.chat_type, len(attachments))
        response = self.__copywriter.invoke([SystemMessage(system_prompt), HumanMessage(self.__raw_prompt)])
        upscaled_prompt = parse_ai_message_content(response)
        parameters = replace(parameters, prompt = upscaled_prompt)
        log.t(f"Finished video prompt correction, new size is {len(upscaled_prompt)} characters")

        # and finally, we launch an asynchronous worker to generate the video
        if not VIDEO_GENERATION_SLOTS.acquire(blocking = False):
            raise ExternalServiceError("Video generation service is busy. Please try again later.", VIDEO_GENERATION_FAILED)
        try:
            worker = Thread(
                name = f"video-generator-{self.__di.context.origin.chat_id.hex[:8]}",
                target = self.__run_video_worker,
                kwargs = {
                    "configured_video_gen_tool": self.__video_gen_tool,
                    "parameters": parameters,
                    "root_di": self.__di.without_session(),
                },
                daemon = True,
            )
            worker.start()
        except Exception as e:
            VIDEO_GENERATION_SLOTS.release()
            raise ExternalServiceError("Could not start video generation", VIDEO_GENERATION_FAILED) from e

        return {
            "status": "started",
            "description": "Video generation has started. You will receive a notification when the video is ready.",
            "used_reference_images": len(attachments),
            "ignored_reference_images": len(self.__all_attachments) - len(attachments),
        }

    @staticmethod
    def __run_video_worker(
        configured_video_gen_tool: ConfiguredTool,
        parameters: UnifiedVideoParameters,
        root_di: DI,
    ) -> None:
        try:
            with root_di.new_session() as db:
                worker_di = root_di.with_session(db)

                # generation releases its preflight transaction before polling, but accounting acquires a new one
                generator = worker_di.simple_video_generator(
                    configured_tool = configured_video_gen_tool,
                    parameters = parameters,
                )
                video_url = generator.execute()
                log.t(f"Video generated successfully for chat '{root_di.context.origin.chat_id.hex}'")

                worker_di.release_context()
                worker_di.platform_bot_sdk().set_chat_action(worker_di.target.chat, "upload_video")
                worker_di.platform_bot_sdk().smart_send_video(
                    target_chat = worker_di.target.chat,
                    video_url = video_url,
                )
                log.i(f"Video generated and sent successfully to chat '{root_di.context.origin.chat_id.hex}'")
        except Exception as e:
            log.e(f"Background video generation failed for chat '{root_di.context.origin.chat_id.hex}'", e)

            failure = e if isinstance(e, ServiceError) \
                      else ExternalServiceError(f"Unexpected video generation or delivery failure: {e}", VIDEO_GENERATION_FAILED)
            try:
                with root_di.new_session() as db:
                    notification_di = root_di.with_session(db).refreshed()
                    notification_di.spending_service.validate_message_delivery_pre_flight(
                        chat = notification_di.target.chat,
                        payer_id = notification_di.context.initiator.id,
                    )
                    notification_di.release_context()
                    configured_copywriter_tool = notification_di.tool_choice_resolver.require_tool(
                        purpose = SysAnnouncementsService.TOOL_TYPE,
                        default_tool = default_tool_for(SysAnnouncementsService.TOOL_TYPE),
                    )
                    raw_message = f"Your video could not be generated or delivered.\n\n{str(failure)}"
                    _, notification = notification_di.sys_announcements_service(
                        raw_information = raw_message,
                        target_chat = notification_di.target.chat,
                        configured_tool = configured_copywriter_tool,
                    ).execute()
                    notification_di.release_context()
                    notification_di.platform_bot_sdk().send_text_message(
                        target_chat = notification_di.target.chat,
                        text = str(notification.content),
                    )
            except Exception as notification_error:
                log.e(f"Could not notify chat '{root_di.context.origin.chat_id.hex}' of video generation failure", notification_error)  # ruff: ignore[line-too-long]
        finally:
            VIDEO_GENERATION_SLOTS.release()
