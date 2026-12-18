"""Persist reversible review decisions for Vault mood suggestions."""

from alembic import op
import sqlalchemy as sa

revision = "202612180001"
down_revision = "202612090002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mood_review_decisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "movie_id", sa.Integer, sa.ForeignKey("movies.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("profiles.id", ondelete="SET NULL")),
        sa.Column("lane", sa.String(16), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("identity", sa.String(64), nullable=False),
        sa.Column("evidence", sa.String(64), nullable=False),
        sa.Column("before", sa.JSON, nullable=False),
        sa.Column("after", sa.JSON, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mood_review_movie_id", "mood_review_decisions", ["movie_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_mood_review_movie_id", table_name="mood_review_decisions")
    op.drop_table("mood_review_decisions")
