"""model_updates_dec_2026

Revision ID: cebe8fa73e06
Revises: 276481cfcef2
Create Date: 2026-12-05 23:51:19.544102

"""
from typing import Sequence

from alembic import op
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision: str = "cebe8fa73e06"
down_revision: str | None = "276481cfcef2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TOOL_CHOICE_COLUMNS: tuple[str, ...] = (
    "tool_choice_chat",
    "tool_choice_reasoning",
    "tool_choice_copywriting",
    "tool_choice_vision",
    "tool_choice_hearing",
    "tool_choice_images_gen",
    "tool_choice_videos_gen",
    "tool_choice_search",
    "tool_choice_embedding",
    "tool_choice_api_fiat_exchange",
    "tool_choice_api_crypto_exchange",
    "tool_choice_api_stock_quote",
    "tool_choice_api_twitter",
)

RENAMES: tuple[tuple[str, str], ...] = (
    ("gpt-5.6-luna", "gpt-6-luna"),
    ("gpt-5.6-terra", "gpt-6.1-terra"),
    ("gpt-5.6-sol", "gpt-6.2-sol"),
    ("claude-sonnet-4-6", "claude-sonnet-5-5"),
    ("claude-opus-4-8", "claude-opus-5-5"),
    ("claude-fable-5-1", "claude-fable-5-2"),
    ("gemini-flash-lite-latest", "gemini-3.5-flash-lite"),
    ("gemini-flash-latest", "gemini-3.8-flash"),
    ("gemini-pro-latest", "gemini-4-carbon"),
    ("sonar", "perplexity/sonar"),
    ("sonar-pro", "perplexity/sonar"),
    ("sonar-reasoning-pro", "perplexity/sonar"),
    ("sonar-deep-research", "perplexity/sonar"),
    ("google/veo-3.1", "google/gemini-omni-1.2-flash"),
    ("google/veo-3.1-fast", "google/gemini-omni-1.2-flash"),
    ("google/gemini-omni-1.1", "google/gemini-omni-1.2-flash"),
    ("bytedance/seedream-4", "bytedance/seedream-4.5"),
    ("black-forest-labs/flux-2-pro", "black-forest-labs/flux-3-image"),
    ("black-forest-labs/flux-2-max", "black-forest-labs/flux-3-image"),
)


def upgrade() -> None:
    for old_id, new_id in RENAMES:
        for column in TOOL_CHOICE_COLUMNS:
            op.execute(text(f"UPDATE simulants SET {column} = '{new_id}' WHERE {column} = '{old_id}'"))


def downgrade() -> None:
    # multiple old IDs map to the same replacement and cannot be recovered
    pass
