"""multi-tenant: empresas, usuários, sessões, tokens; tenant_id + RLS; Lab = tenant 1; AES-256-GCM; papel os_app

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

from app.core import crypto
from app.core.config import settings

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABELAS = ["hypervisor_connections", "hosts", "virtual_machines", "metrics", "incidents", "recommendations",
           "app_settings"]
POLICY = "tenant_id = NULLIF(current_setting('app.tenant', true), '')::int"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # ponytail: só Postgres (produção). Em dev com SQLite, apague o .db e rode de novo do zero.
        raise RuntimeError("a migration 0007 exige PostgreSQL")

    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("estado", sa.String(16), nullable=False), sa.Column("trial_ate", sa.DateTime(timezone=True)),
        sa.Column("dek_cifrada", sa.LargeBinary, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), index=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True), sa.Column("nome", sa.String(160)),
        sa.Column("senha_hash", sa.String(255)), sa.Column("google_sub", sa.String(64), unique=True),
        sa.Column("papel", sa.String(16), nullable=False),
        sa.Column("email_confirmado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table(
        "sessoes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="CASCADE"), index=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), index=True),
        sa.Column("email", sa.String(255), nullable=False), sa.Column("papel", sa.String(16), nullable=False),
        sa.Column("origem", sa.String(16), nullable=False), sa.Column("ip", sa.String(64)),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ultimo_uso", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table(
        "tokens_uso",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("tipo", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False), sa.Column("papel", sa.String(16)),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="CASCADE")),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("usado_em", sa.DateTime(timezone=True)))

    # Lab = empresa 1, dona de tudo que já existe
    dek = crypto.nova_dek()
    bind.execute(sa.text("INSERT INTO tenants (id, nome, slug, estado, dek_cifrada) VALUES (1, 'Lab', 'lab', 'ativo', :d)"),
                 {"d": crypto.embrulhar_dek(dek, 1)})
    bind.execute(sa.text("SELECT setval(pg_get_serial_sequence('tenants', 'id'), 1)"))

    for t in TABELAS:
        op.execute(f"ALTER TABLE {t} ADD COLUMN tenant_id integer NOT NULL DEFAULT 1 "
                   f"REFERENCES tenants(id) ON DELETE CASCADE")
        op.execute(f"ALTER TABLE {t} ALTER COLUMN tenant_id DROP DEFAULT")
        if t != "metrics":  # métricas já são filtradas por vm_id/tempo; índice extra só custaria escrita
            op.create_index(f"ix_{t}_tenant_id", t, ["tenant_id"])

    op.drop_constraint("uq_incidents_origem_external_id", "incidents", type_="unique")
    op.create_unique_constraint("uq_incidents_tenant_origem_external_id", "incidents",
                                ["tenant_id", "origem", "external_id"])
    op.execute("ALTER TABLE app_settings DROP CONSTRAINT app_settings_pkey")
    op.create_primary_key("app_settings_pkey", "app_settings", ["tenant_id", "chave"])

    # usuários do JSON antigo -> tabela usuarios (hash scrypt; vira Argon2id no próximo login)
    row = bind.execute(sa.text("SELECT valor_criptografado FROM app_settings WHERE chave = 'usuarios'")).first()
    if row:
        for login, dados in crypto.decifrar_legado(bytes(row[0])).items():
            bind.execute(sa.text("INSERT INTO usuarios (tenant_id, email, senha_hash, papel, email_confirmado) "
                                 "VALUES (1, :e, :h, 'admin', true)"), {"e": login.strip().lower(), "h": dados["hash"]})
        bind.execute(sa.text("DELETE FROM app_settings WHERE chave = 'usuarios'"))

    # Fernet -> AES-256-GCM com a DEK do Lab
    for id_, blob in bind.execute(sa.text("SELECT id, credenciais_criptografadas FROM hypervisor_connections")).all():
        bind.execute(sa.text("UPDATE hypervisor_connections SET credenciais_criptografadas = :b WHERE id = :i"),
                     {"b": crypto.cifrar(dek, crypto.decifrar_legado(bytes(blob)), 1, "conexao"), "i": id_})
    for chave, blob in bind.execute(sa.text("SELECT chave, valor_criptografado FROM app_settings")).all():
        bind.execute(sa.text("UPDATE app_settings SET valor_criptografado = :b WHERE tenant_id = 1 AND chave = :c"),
                     {"b": crypto.cifrar(dek, crypto.decifrar_legado(bytes(blob)), 1, f"setting:{chave}"), "c": chave})

    # RLS: o app conecta como os_app (não dono das tabelas), então as policies valem sem FORCE;
    # o dono do schema (migrações) continua enxergando tudo.
    for t in TABELAS:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolamento ON {t} USING ({POLICY}) WITH CHECK ({POLICY})")

    if settings.app_db_password:
        senha = settings.app_db_password.replace("'", "''")
        op.execute(f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'os_app') THEN
                CREATE ROLE os_app LOGIN PASSWORD '{senha}' NOSUPERUSER NOBYPASSRLS;
            END IF; END $$""")
        op.execute("GRANT USAGE ON SCHEMA public TO os_app")
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO os_app")
        op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO os_app")
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO os_app")
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO os_app")


def downgrade() -> None:
    raise RuntimeError("0007 não tem volta: restaure o backup feito antes do deploy")
