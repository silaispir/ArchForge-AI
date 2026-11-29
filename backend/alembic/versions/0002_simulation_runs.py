"""Persist project-associated simulation results."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("project_id", sa.String(80), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("architecture_name", sa.String(100), nullable=False),
        sa.Column("architecture", sa.JSON(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("observations", sa.JSON(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_simulation_runs_project_created_id", "simulation_runs",
                    ["project_id", "created_at", "id"], if_not_exists=True)


def downgrade():
    op.drop_index("ix_simulation_runs_project_created_id", table_name="simulation_runs")
    op.drop_table("simulation_runs")
