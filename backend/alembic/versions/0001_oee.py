"""Create the OEE shift, review, and replay tables."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_oee"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shifts",
        sa.Column("machine_id", sa.String(100), primary_key=True),
        sa.Column("shift_id", sa.String(100), primary_key=True),
        sa.Column("source", JSONB(), nullable=False),
    )
    op.create_table(
        "stop_reviews",
        sa.Column("machine_id", sa.String(100), primary_key=True),
        sa.Column("shift_id", sa.String(100), primary_key=True),
        sa.Column("record_id", sa.String(100), primary_key=True),
        sa.Column("suggestion", JSONB()),
        sa.Column("decision", sa.String(20)),
        sa.ForeignKeyConstraint(("machine_id", "shift_id"), ("shifts.machine_id", "shifts.shift_id")),
        sa.CheckConstraint(
            "decision IN ('breakdown', 'changeover', 'material', 'other')",
            name="ck_stop_reviews_decision",
        ),
    )
    op.create_table(
        "replay_runs",
        sa.Column("run_id", sa.String(100), primary_key=True),
        sa.Column("machine_id", sa.String(100), nullable=False),
        sa.Column("shift_id", sa.String(100), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("state_since", sa.String(48), nullable=False),
        sa.Column("occurred_at", sa.String(48), nullable=False),
        sa.Column("cycles", sa.Integer(), nullable=False),
        sa.Column("produced", sa.Integer(), nullable=False),
        sa.Column("downtime_seconds", sa.Float(), nullable=False),
        sa.Column("finished", sa.Boolean(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False),
        sa.Column("last_priority", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(("machine_id", "shift_id"), ("shifts.machine_id", "shifts.shift_id")),
    )
    op.create_table(
        "replay_events",
        sa.Column("run_id", sa.String(100), sa.ForeignKey("replay_runs.run_id"), primary_key=True),
        sa.Column("event_id", sa.String(100), primary_key=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.UniqueConstraint("run_id", "seq", name="uq_replay_events_run_seq"),
    )


def downgrade() -> None:
    op.drop_table("replay_events")
    op.drop_table("replay_runs")
    op.drop_table("stop_reviews")
    op.drop_table("shifts")
