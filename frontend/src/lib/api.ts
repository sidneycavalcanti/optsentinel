/** Cookie os_csrf repetido no header em toda escrita (double-submit; o backend recusa sem ele). */
function csrf(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const m = document.cookie.match(/(?:^|; )os_csrf=([^;]+)/);
  return m ? { "x-csrf-token": decodeURIComponent(m[1]) } : {};
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.method && init.method !== "GET" ? csrf() : {}), ...init?.headers },
    cache: "no-store",
  });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/") && !path.startsWith("/cadastro")) {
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

// Capacidade (/api/capacity)
export type Recurso = { media: number; p95: number; pico: number; atual: number; recomendado: number; acao: Acao };
export type Fonte = "agente" | "hypervisor";
export type Acao = "aumentar" | "reduzir" | "manter" | "desligada" | "coletando";
export type VMCap = {
  id: number; nome: string; host: string | null; status: string; hypervisor: string | null; site: string | null;
  vcpu: number; ram_gb: number; cobertura_dias: number; incidentes: number; incidentes_host: number;
  fontes: { cpu: Fonte; ram: Fonte };
  cpu: Recurso | null; ram: Recurso | null; acao: Acao; confianca: "alta" | "media" | "baixa" | null;
  justificativa: string[]; avisos: string[];
};
export type HostCap = {
  id: number; nome: string; cluster: string | null; site: string | null; status: string; incidentes: number; cpu_cores: number | null; ram_total_gb: number; vms_ligadas: number;
  vcpu_alocadas: number; vcpu_depois: number; razao_vcpu: number | null; razao_vcpu_depois: number | null;
  ram_alocada_gb: number; ram_depois_gb: number; ram_alocada_pct: number | null; ram_depois_pct: number | null;
  nivel_cpu: Saude; nivel_ram: Saude;
};
export type GrupoConsolidacao = {
  grupo: string; site: string | null; hosts: number; necessarios_hoje: number; necessarios_depois: number; reserva: number;
  liberaveis: string[]; nucleos_liberaveis: number; economia_ano: number;
};
export type PrevisaoRecurso = { uso_atual: number; capacidade: number; unidade: string; crescimento_mes: number; meses_ate_limite: number | null };
export type Previsao = { id: number; nome: string; site: string | null; dias_dados: number; ram: PrevisaoRecurso | null; cpu: PrevisaoRecurso | null };
export type Capacidade = {
  dias: number;
  site: string | null;
  sites: string[];
  consolidacao: { grupos: GrupoConsolidacao[]; custos: { nucleo_ano: number; host_ano: number; moeda: string }; economia_ano: number; hosts_liberaveis: number };
  previsao: Previsao[];
  resumo: Record<Acao, number> & { com_sobra: number; vcpu_liberaveis: number; ram_liberavel_gb: number; vcpu_necessarias: number; ram_necessaria_gb: number };
  hosts: HostCap[];
  vms: VMCap[];
  metodo: { cpu_alvo: number; ram_alvo: number; cpu_sub: number; cpu_sobra: number; ram_sub: number; ram_sobra: number; razao_cpu: [number, number]; ram_aloc: [number, number] };
};

