"""Сохраняем выбранную скорость и точку отсчёта часов прогона."""

from alembic import op
import sqlalchemy as sa

revision = "0006_replay_speed"
down_revision = "0005_remove_demo_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("replay_runs", sa.Column("speed_multiplier", sa.Integer(), nullable=False, server_default=sa.text("1")))
    op.add_column("replay_runs", sa.Column("clock_origin", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("replay_runs", "clock_origin")
    op.drop_column("replay_runs", "speed_multiplier")
