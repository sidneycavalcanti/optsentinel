"""ip vm e incidentes externos

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09 13:44:50.512975

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("incidents") as b:  # batch: SQLite não faz ALTER ADD CONSTRAINT
        b.add_column(sa.Column("external_id", sa.String(length=128), nullable=True))
        b.add_column(sa.Column("alvo", sa.String(length=255), nullable=False, server_default="?"))
        b.create_unique_constraint("uq_incidents_origem_external_id", ["origem", "external_id"])
    op.add_column("virtual_machines", sa.Column("ip", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("virtual_machines", "ip")
    with op.batch_alter_table("incidents") as b:
        b.drop_constraint("uq_incidents_origem_external_id", type_="unique")
        b.drop_column("alvo")
        b.drop_column("external_id")
