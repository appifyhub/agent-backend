"""models_patch_dec_2026

Revision ID: 8543b327c2b2
Revises: cebe8fa73e06
Create Date: 2026-12-12 15:29:33.618960

"""
from typing import Sequence

from alembic import op
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision: str = "8543b327c2b2"
down_revision: str | None = "cebe8fa73e06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_ID = "gpt-6.2-astra"
NEW_ID = "gpt-6.3-astra"

TOOL_CHOICE_COLUMNS: tuple[str, ...] = (
    "tool_choice_chat",
    "tool_choice_reasoning",
    "tool_choice_copywriting",
    "tool_choice_vision",
)


def upgrade() -> None:
    for column in TOOL_CHOICE_COLUMNS:
        op.execute(text(f"UPDATE simulants SET {column} = '{NEW_ID}' WHERE {column} = '{OLD_ID}'"))


def downgrade() -> None:
    for column in TOOL_CHOICE_COLUMNS:
        op.execute(text(f"UPDATE simulants SET {column} = '{OLD_ID}' WHERE {column} = '{NEW_ID}'"))
