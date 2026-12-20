from typing import cast
from unittest import TestCase

import stubs
from fakes.fake_chat_model import FakeChatModel
from util.di_utils import di_for_tests

from di.di import DI
from features.announcements.release_summary_service import ReleaseSummaryService
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.external_tools.intelligence_presets import default_tool_for
from features.integrations.integration_config import BACKGROUND_AGENT


class ReleaseSummaryServiceTest(TestCase):

    di: DI
    tool: ConfiguredTool
    model: FakeChatModel

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        agent = self.di.user_repo.save(stubs.domain.user(id = BACKGROUND_AGENT.id))
        self.di = self.di.with_context(initiator = agent)
        self.tool = self.di.tool_choice_resolver.require_tool(
            ToolType.copywriting,
            default_tool_for(ToolType.copywriting),
        )
        self.model = cast(FakeChatModel, self.di.base_chat_langchain_model(self.tool))

    def test_github_without_existing_pr_body_uses_raw_notes(self):
        self.model.responses.append(stubs.external.ai_message(content = "Release notes"))

        result = ReleaseSummaryService("raw notes", None, self.tool, self.di).execute()

        self.assertEqual(result.content, "Release notes")
        self.assertEqual(len(self.model.prompts), 1)
        self.assertEqual(self.model.prompts[0][-1].content, "raw notes")
        self.assertNotIn("new GitHub pull request description or an update to an existing one", str(self.model.prompts[0][0].content))

    def test_github_with_existing_pr_body_strips_and_delimits_input(self):
        self.model.responses.append(stubs.external.ai_message(content = "PR notes"))

        result = ReleaseSummaryService(
            "raw notes",
            None,
            self.tool,
            self.di,
            existing_pr_body = "  \nKeep migration note\n  ",
        ).execute()

        self.assertEqual(result.content, "PR notes")
        self.assertEqual(len(self.model.prompts), 1)
        self.assertEqual(
            self.model.prompts[0][-1].content,
            "# New release changes\n\nraw notes\n\n# Existing PR description\n\nKeep migration note",
        )
        self.assertIn("new GitHub pull request description or an update to an existing one", str(self.model.prompts[0][0].content))

    def test_whitespace_only_existing_pr_body_is_ignored(self):
        self.model.responses.append(stubs.external.ai_message(content = "Release notes"))

        ReleaseSummaryService(
            "raw notes",
            None,
            self.tool,
            self.di,
            existing_pr_body = "   \n\t  ",
        ).execute()

        self.assertEqual(self.model.prompts[0][-1].content, "raw notes")
        self.assertNotIn("new GitHub pull request description or an update to an existing one", str(self.model.prompts[0][0].content))

    def test_target_chat_ignores_existing_pr_body(self):
        chat = stubs.domain.chat_config()
        self.model.responses.append(stubs.external.ai_message(content = "Chat notes"))

        ReleaseSummaryService(
            "raw notes",
            chat,
            self.tool,
            self.di,
            existing_pr_body = "Keep migration note",
        ).execute()

        self.assertEqual(self.model.prompts[0][-1].content, "raw notes")
        self.assertNotIn("new GitHub pull request description or an update to an existing one", str(self.model.prompts[0][0].content))
