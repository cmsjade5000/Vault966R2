"""Add spoiler-free content labels and film original language."""

from alembic import op
import sqlalchemy as sa

revision = "202612090002"
down_revision = "202612090001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for field, limit in (("scare_level", 8), ("gore_level", 8), ("original_language", 2)):
        op.add_column("movies", sa.Column(field, sa.String(limit), nullable=True))


def downgrade() -> None:
    for field in ("original_language", "gore_level", "scare_level"):
        op.drop_column("movies", field)
