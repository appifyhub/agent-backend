"""burst_processing_started_at

Revision ID: fc97502b74ce
Revises: 8543b327c2b2
Create Date: 2026-12-26 22:19:02.145347

"""
from typing import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fc97502b74ce"
down_revision: str | None = "8543b327c2b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_message_bursts", sa.Column("processing_started_at", sa.DateTime(), nullable = True))
    op.execute(sa.text("UPDATE chat_message_bursts SET processing_started_at = process_after WHERE is_processing = true"))


def downgrade() -> None:
    op.drop_column("chat_message_bursts", "processing_started_at")
