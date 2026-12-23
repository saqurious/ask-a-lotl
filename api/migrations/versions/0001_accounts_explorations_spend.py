"""Users, explorations, their versions, candidates and daily spend.

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

Json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
Time = sa.DateTime(timezone=True)


def _key(table: str, column: str, target: str, cascade: bool = True) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"],
                                   ondelete="CASCADE" if cascade else None,
                                   name=f"fk_{table}_{column}")


def upgrade() -> None:
    # SQL Server refuses two cascade routes to one table. There, candidates are removed only
    # through their map version, which itself goes with its exploration and user.
    every_route = op.get_context().dialect.name != "mssql"
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_subject", sa.Unicode(255), nullable=False),
        sa.Column("email", sa.Unicode(320)),
        sa.Column("created_at", Time, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("external_subject", name="uq_users_external_subject"),
    )
    op.create_table(
        "explorations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Unicode(120)),
        sa.Column("seed_terms", Json, nullable=False),
        sa.Column("current_version_id", sa.Uuid()),
        sa.Column("saved_at", Time),
        sa.Column("updated_at", Time, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_explorations"),
        _key("explorations", "user_id", "users"),
    )
    op.create_index("ix_explorations_user_id", "explorations", ["user_id"])
    op.create_table(
        "exploration_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("snapshot", Json, nullable=False),
        sa.Column("pool_hash", sa.Unicode(24), nullable=False),
        sa.Column("model_version", sa.Unicode(100), nullable=False),
        sa.Column("prompt_version", sa.Unicode(20), nullable=False),
        sa.Column("generated_at", Time, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_exploration_versions"),
        _key("exploration_versions", "exploration_id", "explorations"),
    )
    op.create_index("ix_exploration_versions_exploration_id", "exploration_versions",
                    ["exploration_id"])
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("gap_id", sa.Unicode(16), nullable=False),
        sa.Column("title", sa.UnicodeText(), nullable=False),
        sa.Column("gap_text", sa.UnicodeText(), nullable=False),
        sa.Column("domain_tag", sa.Unicode(200), nullable=False),
        sa.Column("theme", sa.UnicodeText(), nullable=False),
        sa.Column("source_work_ids", Json, nullable=False),
        sa.Column("status", sa.Unicode(8), nullable=False),
        sa.Column("added_at", Time, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_candidates"),
        sa.UniqueConstraint("version_id", "gap_id", name="uq_candidates_version_id"),
        _key("candidates", "exploration_id", "explorations", every_route),
        _key("candidates", "version_id", "exploration_versions"),
        _key("candidates", "user_id", "users", every_route),
    )
    op.create_index("ix_candidates_exploration_id", "candidates", ["exploration_id"])
    op.create_index("ix_candidates_user_id", "candidates", ["user_id"])
    op.create_table(
        "daily_spend",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("llm_cost_usd", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("day", name="pk_daily_spend"),
    )


def downgrade() -> None:
    for table in ("daily_spend", "candidates", "exploration_versions", "explorations", "users"):
        op.drop_table(table)
