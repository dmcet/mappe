"""A CV uploaded as PDF: where the file lies.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cv", sa.Column("source_file", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("cv") as batch:
        batch.drop_column("source_file")
