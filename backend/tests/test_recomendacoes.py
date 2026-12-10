"""Recomendações acionáveis: impacto bloqueia sem capacidade, aprovação audita antes de executar, rejeição."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Metric, Recommendation, VirtualMachine, agora
from app.core.recomendacoes import aprovar, sincronizar
from app.main import app


class FakeConnector:
    def __init__(self, pendente=False, erro=None):
        self.chamadas, self.pendente, self.erro = [], pendente, erro

    def reconfigure(self, ext, vcpu, ram):
        self.chamadas.append((ext, vcpu, ram))
        if self.erro:
            raise RuntimeError(self.erro)
        return self.pendente

    def close(self):
        pass


def _vm(db, conn, host, nome, vcpu, ram, cpu, ram_pct):
    vm = VirtualMachine(connection_id=conn.id, host_id=host.id, external_id=f"qemu/{nome}", nome=nome,
                        vcpu=vcpu, ram_gb=ram, status="ligada")
    db.add(vm)
    db.flush()
    for h in range(3 * 24):
        t = agora() - timedelta(hours=h)
        db.add_all([Metric(timestamp=t, vm_id=vm.id, tipo="cpu_pct", valor=cpu),
                    Metric(timestamp=t, vm_id=vm.id, tipo="ram_pct_agente", valor=ram_pct)])
    return vm


def test_recomendacoes():
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="proxmox", nome="pve-rec", host="pve", porta=8006,
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.flush()
        apertado = Host(connection_id=conn.id, external_id="rec1", nome="rec1", status="online", cpu_cores=16, ram_total_gb=7)
        folgado = Host(connection_id=conn.id, external_id="rec2", nome="rec2", status="online", cpu_cores=16, ram_total_gb=64)
        db.add_all([apertado, folgado])
        db.flush()
        cheia = _vm(db, conn, apertado, "rec-cheia", 2, 6, 50, 95)  # RAM 6 -> 8 GB, host só tem 1 livre
        ociosa = _vm(db, conn, folgado, "rec-ociosa", 8, 16, 5, 20)  # reduz para 4 vCPU / 8 GB
        db.commit()
        sincronizar(db)
        sincronizar(db)  # idempotente: atualiza, não duplica
        rc = db.scalars(select_rec(cheia.id)).all()
        ro = db.scalars(select_rec(ociosa.id)).all()
        assert len(rc) == 1 and len(ro) == 1
        rc, ro = rc[0], ro[0]
        assert rc.status == "bloqueada" and rc.nivel_risco == "alto"
        assert "host rec1 só tem 1 GB livres, faltam 1 GB" in rc.impacto_resumo
        assert ro.status == "pendente" and ro.requer_reboot and (ro.vcpu_novo, ro.ram_nova_gb) == (4, 8)

        # executor: aprova (auditoria) e chama o hypervisor só com o que muda
        fake = FakeConnector(pendente=True)
        aprovar(db, ro, "admin", fake)
        assert fake.chamadas == [("qemu/rec-ociosa", 4, 8.0)]
        assert ro.status == "aguardando_reinicio" and ro.aprovado_por == "admin" and ro.aprovado_em and ro.aplicado_em
        sincronizar(db)  # carência: não recria recomendação para a VM recém-ajustada
        assert db.scalars(select_rec(ociosa.id)).all() == [ro]
        rc_id, ro_id = rc.id, ro.id

    c = TestClient(app)
    assert c.post(f"/api/recommendations/{rc_id}/approve").status_code == 409  # bloqueada não executa
    assert c.post(f"/api/recommendations/{ro_id}/approve").status_code == 409  # já executada
    r = c.post(f"/api/recommendations/{rc_id}/reject").json()
    assert r["status"] == "rejeitada" and r["vm"] == "rec-cheia"
    lista = c.get(f"/api/recommendations?vm_id={rc_id and r['vm_id']}").json()
    assert [x["status"] for x in lista] == ["rejeitada"]


def test_falha_do_hypervisor_fica_auditada():
    with SessionLocal() as db:
        vm = db.scalar(select_vm("rec-cheia"))
        rec = Recommendation(vm_id=vm.id, acao="aumentar", justificativa="t", confianca=0.5, gerado_por_provider="regras",
                             status="pendente", vcpu_antes=vm.vcpu, ram_antes_gb=vm.ram_gb, vcpu_novo=vm.vcpu, ram_nova_gb=7)
        db.add(rec)
        db.commit()
        aprovar(db, rec, "admin", FakeConnector(erro="hot-add desabilitado"))
        assert rec.status == "falhou" and rec.erro == "hot-add desabilitado" and rec.aprovado_por == "admin"
        assert vm.ram_gb == 6  # não mudou no inventário


def select_rec(vm_id):
    from sqlalchemy import select
    return select(Recommendation).where(Recommendation.vm_id == vm_id)


def select_vm(nome):
    from sqlalchemy import select
    return select(VirtualMachine).where(VirtualMachine.nome == nome)
