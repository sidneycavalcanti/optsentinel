"""retenção das métricas: 400 dias (cobre a alta temporada do ano anterior)

Revision ID: 0006
Revises: 0005
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SELECT add_retention_policy('metrics', INTERVAL '400 days', if_not_exists => true)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SELECT remove_retention_policy('metrics', if_exists => true)")
