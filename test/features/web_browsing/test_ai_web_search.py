from json import loads
from typing import cast
from unittest import TestCase
from unittest.mock import patch

from fakes.fake_google_ai_client import FakeGoogleAIClient
from fakes.fake_http_client import FakeHTTPClient
from fakes.fake_x_ai_client import FakeXAIClient
from httpx import HTTPTransport, Request, Response
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from stubs import domain, external
from util.di_utils import FakeInterceptor, di_for_tests
from xai_sdk.proto import chat_pb2

from di.di import DI
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.external_tools.external_tool_library import GEMINI_3_8_FLASH, GROK_4_3, SONAR
from features.external_tools.external_tool_provider_library import ANTHROPIC
from util.error_codes import EXTERNAL_EMPTY_RESPONSE, UNSUPPORTED_PROVIDER, WEB_SEARCH_FAILED
from util.errors import ConfigurationError, ExternalServiceError


class AIWebSearchPerplexityTest(TestCase):

    ENDPOINT = "https://api.perplexity.ai/v1/responses"

    di: DI
    tool: ConfiguredTool
    http: FakeHTTPClient

    def setUp(self):
        # exercise the real LangChain model and provider SDK; intercept only the outbound HTTP transport
        interceptor = FakeInterceptor()
        interceptor.register_factory(BaseChatModel, lambda request: request.factory(request.di, *request.args, **request.kwargs))
        self.di = self.enterContext(di_for_tests(interceptor))
        initiator = self.di.user_repo.save(domain.user(credit_balance = 100.0))
        self.di = self.di.with_context(initiator = initiator, origin = domain.chat_config())
        self.tool = domain.configured_tool(
            definition = SONAR, purpose = ToolType.search, payer_id = initiator.id, uses_credits = True,
        )
        self.http = cast(FakeHTTPClient, self.di.http_client())
        self.enterContext(patch.object(HTTPTransport, "handle_request", side_effect = self.__handle_sdk_request))

    def __handle_sdk_request(self, request: Request) -> Response:
        response = self.http.post(str(request.url), json = loads(request.content))
        return Response(response.status_code, headers = response.headers, content = response.content)

    def test_perplexity_path_returns_ai_message_with_sources(self):
        self.http.post_responses[self.ENDPOINT].append(external.perplexity_agent_response(
            "answer text[web:1]", search_count = 2, source_url = "https://example.com/article",
        ))
        self.http.post_responses[self.ENDPOINT].append(external.perplexity_agent_response("no search"))

        result = self.di.ai_web_search("query", self.tool).execute()

        self.assertIsInstance(result, AIMessage)
        self.assertEqual(result.content, "answer text[web:1]\n\nSources:\n- [example.com](https://example.com/short)")
        request, = self.http.post_requests
        system_message, query_message = request[1]["json"]["input"]
        self.assertEqual(system_message["role"], "system")
        self.assertTrue(system_message["content"])
        self.assertEqual((query_message["role"], query_message["content"]), ("user", "query"))
        self.assertEqual(request[1]["json"]["tools"], [{"type": "web_search"}])
        self.assertNotIn("temperature", request[1]["json"])
        records = self.di.usage_record_repo.get_by_user(self.tool.payer_id)
        fee = SONAR.cost_estimate.web_search_query
        self.assertEqual([r.api_call_cost_credits for r in records if r.input_tokens is None], [fee, fee])
        self.assertEqual([(r.input_tokens, r.output_tokens) for r in records if r.input_tokens is not None], [(12, 3)])

        followup = self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(followup.content, "no search")
        records = self.di.usage_record_repo.get_by_user(self.tool.payer_id)
        self.assertCountEqual(
            [(record.input_tokens, record.output_tokens, record.total_tokens) for record in records],
            [(12, 3, 15), (12, 3, 15), (None, None, None), (None, None, None)],
        )
        payer = self.di.user_repo.get(self.tool.payer_id)
        assert payer is not None
        self.assertAlmostEqual(payer.credit_balance, 100.0 - sum(record.total_cost_credits for record in records))

    def test_perplexity_empty_answer_only_charges_reported_searches(self):
        self.http.post_responses[self.ENDPOINT].append(external.perplexity_agent_response("", search_count = 1))

        with self.assertRaises(ExternalServiceError) as raised:
            self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(raised.exception.error_code, EXTERNAL_EMPTY_RESPONSE)
        records = self.di.usage_record_repo.get_by_user(self.tool.payer_id)
        failed, = [record for record in records if record.is_failed]
        search, = [record for record in records if not record.is_failed]
        self.assertEqual((failed.input_tokens, failed.output_tokens, failed.total_tokens), (12, 0, 12))
        self.assertEqual(search.api_call_cost_credits, SONAR.cost_estimate.web_search_query)
        self.assertAlmostEqual(self.di.user_repo.get(self.tool.payer_id).credit_balance, 100.0 - search.total_cost_credits)

    def test_perplexity_provider_error_records_failure_without_charge(self):
        self.http.post_responses[self.ENDPOINT].append(external.http_json_response({"error": "invalid API key"}, status_code = 401))  # ruff: ignore[line-too-long]

        with self.assertRaises(ExternalServiceError) as raised:
            self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(raised.exception.error_code, WEB_SEARCH_FAILED)
        record, = self.di.usage_record_repo.get_by_user(self.tool.payer_id)
        self.assertTrue(record.is_failed)
        self.assertEqual(self.di.user_repo.get(self.tool.payer_id).credit_balance, 100.0)


class AIWebSearchGoogleTest(TestCase):

    di: DI
    tool: ConfiguredTool
    client: FakeGoogleAIClient

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.di = self.di.with_context(initiator = domain.user())
        self.tool = domain.configured_tool(definition = GEMINI_3_8_FLASH, purpose = ToolType.search)
        self.client = cast(FakeGoogleAIClient, self.di.base_google_ai_client(self.tool.token.get_secret_value()))

    def test_google_path_returns_ai_message_with_sources(self):
        self.client.models.responses.append(external.google_grounding_response(
            grounding_chunks = [external.google_grounding_chunk()],
        ))

        result = self.di.ai_web_search("query", self.tool).execute()

        self.assertIsInstance(result, AIMessage)
        self.assertEqual(result.content, "Google answer\n\nSources:\n- [example.com](https://example.com/short)")
        request, = self.client.models.requests
        self.assertEqual(request["model"], self.tool.definition.id)
        self.assertEqual(request["contents"], "query")
        self.assertEqual(request["config"].http_options.api_version, "v1beta")
        tool, = request["config"].tools
        self.assertIsNotNone(tool.google_search)

    def test_google_raises_on_no_candidates(self):
        self.client.models.responses.append(external.google_grounding_response(candidates = []))

        with self.assertRaises(ExternalServiceError) as raised:
            self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(raised.exception.error_code, EXTERNAL_EMPTY_RESPONSE)
        self.assertIn("No candidates", str(raised.exception))

    def test_google_raises_on_empty_answer(self):
        self.client.models.responses.append(external.google_grounding_response(text = ""))

        with self.assertRaises(ExternalServiceError) as raised:
            self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(raised.exception.error_code, EXTERNAL_EMPTY_RESPONSE)
        self.assertIn("empty answer", str(raised.exception))


class AIWebSearchXAITest(TestCase):

    di: DI
    tool: ConfiguredTool
    client: FakeXAIClient

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.di = self.di.with_context(initiator = domain.user(), origin = domain.chat_config())
        self.tool = domain.configured_tool(definition = GROK_4_3, purpose = ToolType.search)
        self.client = cast(FakeXAIClient, self.di.base_x_ai_client(self.tool))

    def test_xai_path_uses_both_search_tools(self):
        self.client.chat.responses.append(external.x_ai_chat_response(citations = ["https://example.com/page"]))

        result = self.di.ai_web_search("query", self.tool).execute()

        self.assertIsInstance(result, AIMessage)
        self.assertEqual(result.content, "xAI answer\n\nSources:\n- [example.com](https://example.com/short)")
        request, = self.client.chat.requests
        self.assertEqual(request["model"], self.tool.definition.id)
        self.assertEqual(len(request["messages"]), 2)
        self.assertEqual(request["messages"][0].role, chat_pb2.MessageRole.ROLE_SYSTEM)
        self.assertTrue(request["messages"][0].content[0].text)
        self.assertEqual(request["messages"][1].role, chat_pb2.MessageRole.ROLE_USER)
        self.assertEqual(request["messages"][1].content[0].text, "query")
        web_tool, x_tool = request["tools"]
        self.assertTrue(web_tool.HasField("web_search"))
        self.assertTrue(x_tool.HasField("x_search"))
        self.assertEqual(request["include"], ["inline_citations"])

    def test_xai_raises_on_empty_answer(self):
        self.client.chat.responses.append(external.x_ai_chat_response(content = ""))

        with self.assertRaises(ExternalServiceError) as raised:
            self.di.ai_web_search("query", self.tool).execute()

        self.assertEqual(raised.exception.error_code, EXTERNAL_EMPTY_RESPONSE)


class AIWebSearchProviderBranchingTest(TestCase):

    def test_unsupported_provider_raises_configuration_error(self):
        di = self.enterContext(di_for_tests())
        configured = domain.configured_tool(
            definition = domain.external_tool(provider = ANTHROPIC, types = [ToolType.search]),
            purpose = ToolType.search,
        )

        with self.assertRaises(ConfigurationError) as raised:
            di.ai_web_search("query", configured).execute()

        self.assertEqual(raised.exception.error_code, UNSUPPORTED_PROVIDER)
