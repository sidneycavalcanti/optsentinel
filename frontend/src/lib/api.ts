export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
    cache: "no-store",
  });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
    window.location.href = "/login";
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export type TipoMetrica = "cpu_pct" | "ram_pct" | "disk_iops" | "disk_mbs" | "net_mbps";

/** Linha do histórico agregado: t (ms) + média e pico de cada métrica no balde. */
export type PontoHistorico = { t: number } & Partial<Record<TipoMetrica | `${TipoMetrica}_pico`, number>>;

export type Severidade = "info" | "atencao" | "critico";

export type Incidente = {
  id: number;
  vm_id: number | null;
  host_id: number | null;
  origem: string;
  alvo: string;
  severidade: Severidade;
  titulo: string;
  descricao: string | null;
  aberto_em: string;
  resolvido_em: string | null;
};

export type Saude = "ok" | "atencao" | "critico" | "sem_dados";

export type VM = {
  id: number;
  nome: string;
  host: string;
  cluster: string | null;
  conexao: string;
  hypervisor: "vmware" | "proxmox" | "hyperv";
  site: string | null;
  ip: string | null;
  incidentes_abertos: number;
  vcpu: number;
  ram_gb: number;
  disco_gb: number | null;
  so: string | null;
  status: string;
  ultima_sincronizacao: string | null;
  metricas: Partial<Record<TipoMetrica, number>>;
  saude: Saude;
};

export type Connection = {
  id: number;
  tipo: string;
  nome: string;
  host: string;
  porta: number;
  verificar_ssl: boolean;
  site: string | null;
  ativo: boolean;
  ultima_sincronizacao: string | null;
  ultimo_erro: string | null;
  criado_em: string;
};

export type Recomendacao = {
  id: number;
  vm_id: number;
  vm: string;
  host: string;
  acao: "aumentar" | "reduzir";
  justificativa: string;
  confianca: number;
  status: "pendente" | "bloqueada" | "aprovada" | "aplicada" | "aguardando_reinicio" | "falhou" | "rejeitada";
  impacto_resumo: string | null;
  nivel_risco: "baixo" | "medio" | "alto" | null;
  requer_reboot: boolean | null;
  aprovado_por: string | null;
  aprovado_em: string | null;
  aplicado_em: string | null;
  criado_em: string;
  vcpu_antes: number | null;
  ram_antes_gb: number | null;
  vcpu_novo: number | null;
  ram_nova_gb: number | null;
  erro: string | null;
};
