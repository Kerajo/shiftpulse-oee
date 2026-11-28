"""Persist the clock of a replay started from the dashboard."""

from alembic import op
import sqlalchemy as sa

revision = "0002_web_replay"
down_revision = "0001_oee"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("replay_runs", sa.Column("web_speed", sa.Float(), nullable=True))
    op.create_index(
        "uq_active_web_replay", "replay_runs", ["machine_id", "shift_id"], unique=True,
        postgresql_where=sa.text("web_speed IS NOT NULL AND NOT finished"),
    )


def downgrade() -> None:
    op.drop_index("uq_active_web_replay", table_name="replay_runs")
    op.drop_column("replay_runs", "web_speed")
