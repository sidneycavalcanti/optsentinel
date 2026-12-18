"""RLS de verdade: mesmo SEM o filtro do ORM, o papel os_app não lê nem grava em outra empresa."""
import os

import pytest
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_PG_APP_URL"), reason="sem Postgres de teste")

COLS = "(tipo, nome, host, porta, credenciais_criptografadas, verificar_ssl, ativo, criado_em, tenant_id)"


def _con(tenant):
    c = create_engine(os.environ["TEST_PG_APP_URL"]).connect()
    c.execute(text("SELECT set_config('app.tenant', :t, false)"), {"t": str(tenant) if tenant else ""})
    return c


def test_rls_isola_sem_filtro_do_orm():
    dono = create_engine(os.environ["TEST_PG_URL"]).connect()
    dono.execute(text("INSERT INTO tenants (id, nome, slug, estado, dek_cifrada) "
                      "VALUES (2, 'B', 'b', 'trial', '\\x00') ON CONFLICT DO NOTHING"))
    dono.execute(text(f"INSERT INTO hypervisor_connections {COLS} "
                      "VALUES ('proxmox', 'da-B', 'h', 1, '\\x00', true, true, now(), 2)"))
    dono.commit()

    a = _con(1)
    assert a.execute(text("SELECT count(*) FROM hypervisor_connections WHERE nome = 'da-B'")).scalar() == 0
    assert a.execute(text("UPDATE hypervisor_connections SET nome = 'x' WHERE nome = 'da-B'")).rowcount == 0
    with pytest.raises(Exception):  # WITH CHECK: não grava linha de outra empresa
        a.execute(text(f"INSERT INTO hypervisor_connections {COLS} "
                       "VALUES ('proxmox', 'intrusa', 'h', 1, '\\x00', true, true, now(), 2)"))
    a.rollback()

    assert _con(None).execute(text("SELECT count(*) FROM hypervisor_connections")).scalar() == 0  # sem empresa: nada
    assert _con(2).execute(text("SELECT count(*) FROM hypervisor_connections WHERE nome = 'da-B'")).scalar() == 1


def test_metrics_hypertable_tem_rls():
    a = _con(1)
    assert a.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname = 'metrics'")).scalar() is True


def test_app_conecta_como_os_app_sem_bypass():
    a = _con(1)
    assert a.execute(text("SELECT current_user")).scalar() == "os_app"
    assert a.execute(text("SELECT rolbypassrls FROM pg_roles WHERE rolname = 'os_app'")).scalar() is False


def test_migracao_do_lab():
    """Dados gravados no formato antigo (tests/pg_seed_0006.py) chegam na empresa 1 já no formato novo."""
    from app.core import crypto, senhas
    dono = create_engine(os.environ["TEST_PG_URL"]).connect()
    u = dono.execute(text("SELECT tenant_id, papel, email_confirmado, senha_hash FROM usuarios WHERE email = 'admin'")).one()
    assert u[0] == 1 and u[1] == "admin" and u[2] is True and senhas.confere_senha("senha-do-lab-1", u[3])
    assert dono.execute(text("SELECT count(*) FROM app_settings WHERE chave = 'usuarios'")).scalar() == 0
    dek = crypto.desembrulhar_dek(dono.execute(text("SELECT dek_cifrada FROM tenants WHERE id = 1")).scalar(), 1)
    cred = dono.execute(text("SELECT credenciais_criptografadas FROM hypervisor_connections WHERE nome = 'pve-lab'")).scalar()
    assert cred[:1] == b"\x02" and crypto.decifrar(dek, cred, 1, "conexao")["senha"] == "segredo-pve"
    zab = dono.execute(text("SELECT valor_criptografado FROM app_settings WHERE chave = 'zabbix'")).scalar()
    assert crypto.decifrar(dek, zab, 1, "setting:zabbix")["url"] == "http://z"
