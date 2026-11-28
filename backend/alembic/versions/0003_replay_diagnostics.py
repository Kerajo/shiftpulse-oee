"""Persist diagnostic inputs, simulated time and per-run classification results."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_replay_diagnostics"
down_revision = "0002_web_replay"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("replay_runs", sa.Column("playback_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "replay_diagnostics",
        sa.Column("run_id", sa.String(100), sa.ForeignKey("replay_runs.run_id"), primary_key=True),
        sa.Column("stop_id", sa.String(100), primary_key=True),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("suggestion", JSONB()),
    )
    op.create_index("ix_replay_diagnostics_pending", "replay_diagnostics", ["ready_at"],
                    postgresql_where=sa.text("completed_at IS NULL"))


def downgrade() -> None:
    op.drop_table("replay_diagnostics")
    op.drop_column("replay_runs", "playback_at")
