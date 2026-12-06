from time import time
from typing import Any, Callable

from perplexity import APIError
from perplexity.resources import ResponsesResource
from perplexity.types import ResponseCreateResponse

from features.accounting.spending.spending_service import SpendingService
from features.accounting.usage.usage_tracking_service import UsageTrackingService
from features.external_tools.configured_tool import ConfiguredTool
from util.error_codes import EXTERNAL_EMPTY_RESPONSE, WEB_SEARCH_FAILED
from util.errors import ExternalServiceError


class PerplexitySearchUsageTrackingDecorator:

    __wrapped_responses: ResponsesResource
    __tracking_service: UsageTrackingService
    __spending_service: SpendingService
    __configured_tool: ConfiguredTool
    __rollback_db_session: Callable[[], None]

    def __init__(
        self,
        wrapped_responses: ResponsesResource,
        tracking_service: UsageTrackingService,
        spending_service: SpendingService,
        configured_tool: ConfiguredTool,
        rollback_db_session: Callable[[], None],
    ):
        self.__wrapped_responses = wrapped_responses
        self.__tracking_service = tracking_service
        self.__spending_service = spending_service
        self.__configured_tool = configured_tool
        self.__rollback_db_session = rollback_db_session

    def create(self, **kwargs: Any) -> ResponseCreateResponse:
        self.__spending_service.validate_pre_flight(self.__configured_tool, kwargs["max_output_tokens"], str(kwargs["input"]))
        self.__rollback_db_session()
        start_time = time()
        try:
            response: ResponseCreateResponse = self.__wrapped_responses.create(**kwargs)
            if response is None:
                raise ExternalServiceError("Perplexity search returned no response", EXTERNAL_EMPTY_RESPONSE)
        except Exception as e:
            self.__tracking_service.track_text_model(
                self.__configured_tool.definition, self.__configured_tool.purpose, time() - start_time,
                self.__configured_tool.payer_id, self.__configured_tool.uses_credits, is_failed = True,
            )
            if isinstance(e, APIError):
                raise ExternalServiceError("Perplexity search request failed", WEB_SEARCH_FAILED) from e
            raise

        runtime_seconds = time() - start_time
        usage = response.usage
        has_answer = bool(response.output_text)
        record = self.__tracking_service.track_text_model(
            self.__configured_tool.definition, self.__configured_tool.purpose, runtime_seconds,
            self.__configured_tool.payer_id, self.__configured_tool.uses_credits,
            input_tokens = usage.input_tokens if usage else None,
            output_tokens = usage.output_tokens if usage else None,
            total_tokens = usage.total_tokens if usage else None,
            is_failed = not has_answer,
        )
        cost = record.total_cost_credits if has_answer else 0
        if usage and usage.tool_calls_details and (search := usage.tool_calls_details.get("search_web")) and search.invocation:
            queries = self.__tracking_service.track_web_search_query(
                self.__configured_tool.definition, self.__configured_tool.purpose, runtime_seconds,
                self.__configured_tool.payer_id, self.__configured_tool.uses_credits, search.invocation,
            )
            cost += sum(query.total_cost_credits for query in queries)
        if cost:
            self.__spending_service.deduct(self.__configured_tool, cost)
        return response

    def __getattr__(self, name: str) -> Any:
        return getattr(self.__wrapped_responses, name)
