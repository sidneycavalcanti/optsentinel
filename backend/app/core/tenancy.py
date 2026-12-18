"""Isolamento por empresa (tenant).

Duas travas:
1. toda consulta ORM de modelo com TenantMixin recebe `tenant_id = <tenant atual>` (with_loader_criteria);
2. no Postgres, o RLS compara com `app.tenant`, gravado no início de cada transação (ver migration 0007).

Sem tenant no contexto: consultas não retornam nada (tenant_id IS NULL) e inserts falham (NOT NULL).
"""
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import ForeignKey, event, text
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

_tenant: ContextVar[int | None] = ContextVar("tenant", default=None)
_global: ContextVar[bool] = ContextVar("visao_global", default=False)


def tenant_atual() -> int | None:
    return _tenant.get()


@contextmanager
def usar_tenant(tid: int):
    tok = _tenant.set(tid)
    try:
        yield
    finally:
        _tenant.reset(tok)


@contextmanager
def visao_global():
    """Desliga o filtro do ORM (jobs do sistema, migração). No Postgres o RLS ainda vale para o papel os_app."""
    tok = _global.set(True)
    try:
        yield
    finally:
        _global.reset(tok)


class TenantMixin:
    @declared_attr
    def tenant_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True, default=tenant_atual)


@event.listens_for(Session, "do_orm_execute")
def _filtra_tenant(state):
    if _global.get():
        return
    if (state.is_select and not state.is_column_load and not state.is_relationship_load) or state.is_update or state.is_delete:
        tid = _tenant.get()
        state.statement = state.statement.options(
            with_loader_criteria(TenantMixin, lambda cls: cls.tenant_id == tid, include_aliases=True))


@event.listens_for(Session, "after_begin")
def _rls_postgres(session, transaction, connection):
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('app.tenant', :t, true)"), {"t": str(_tenant.get() or "")})
