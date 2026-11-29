"""Remove obsolete demo reset metadata from existing installations."""

from alembic import op
import sqlalchemy as sa

revision = "0005_remove_demo_reset"
down_revision = "0004_demo_reset_generation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("shifts", "reset_generation")


def downgrade() -> None:
    op.add_column("shifts", sa.Column("reset_generation", sa.Integer(), nullable=False, server_default=sa.text("0")))
