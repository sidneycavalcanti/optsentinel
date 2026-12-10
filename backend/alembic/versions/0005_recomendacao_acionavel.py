"""recomendações acionáveis: valores antes/depois e erro da execução

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

COLS = [("vcpu_antes", sa.Integer()), ("ram_antes_gb", sa.Float()), ("vcpu_novo", sa.Integer()),
        ("ram_nova_gb", sa.Float()), ("erro", sa.Text())]


def upgrade() -> None:
    for nome, tipo in COLS:
        op.add_column("recommendations", sa.Column(nome, tipo, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recommendations") as b:
        for nome, _ in COLS:
            b.drop_column(nome)
