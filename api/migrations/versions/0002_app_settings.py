"""Settings saved from the Admin page.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_settings",
        sa.Column("name", sa.Unicode(64), nullable=False),
        sa.Column("value", sa.UnicodeText(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name", name="pk_app_settings"),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
