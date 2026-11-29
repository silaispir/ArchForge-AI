"""Add local accounts and workspace ownership without assigning legacy projects to a user."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("username", sa.String(40), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(200), nullable=False),
        if_not_exists=True)
    op.create_table("workspaces",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        if_not_exists=True)
    op.create_table("workspace_members",
        sa.Column("workspace_id", sa.String(80), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(80), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role", sa.String(10), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'member', 'viewer')", name="ck_workspace_members_role"),
        if_not_exists=True)
    op.create_table("workspace_projects",
        sa.Column("project_id", sa.String(80), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("workspace_id", sa.String(80), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        if_not_exists=True)
    op.create_table("login_sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(80), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(80), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        if_not_exists=True)
    for table, column in (("workspace_members", "user_id"), ("workspace_projects", "workspace_id"),
                          ("login_sessions", "user_id"), ("login_sessions", "expires_at")):
        op.create_index(f"ix_{table}_{column}", table, [column], if_not_exists=True)


def downgrade():
    # Dropping ownership metadata with private projects present would expose those graphs in local mode.
    if op.get_bind().execute(sa.text("SELECT 1 FROM workspace_projects LIMIT 1")).first():
        raise RuntimeError("Export and remove workspace-owned projects before downgrading account support.")
    for table in ("login_sessions", "workspace_projects", "workspace_members", "workspaces", "users"):
        op.drop_table(table)
