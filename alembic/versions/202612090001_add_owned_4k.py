"""Track explicitly confirmed ownership of a 4K copy."""

from alembic import op
import sqlalchemy as sa

revision = "202612090001"
down_revision = "202610060001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("owned_4k", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("movies", "owned_4k")
