import { apiFetch, apiFetchJson } from "./client";

export type TipoMonitor = "emitidas" | "tomadas";

export interface NotaNacional {
  id: string;
  papel: "prestador" | "tomador" | "intermediario";
  situacao: "autorizada" | "cancelada" | "substituida";
  numero: string | null;
  chave_acesso: string;
  emitida_em: string | null;
  competencia: string | null;
  prestador_doc: string | null;
  prestador_nome: string | null;
  tomador_doc: string | null;
  tomador_nome: string | null;
  descricao: string | null;
  valor_servico: string | null;
  valor_liquido: string | null;
  valor_iss: string | null;
  iss_retido: boolean;
  emitida_pelo_portal: boolean;
  no_sistema: boolean;
  emissao_ref: string | null;
  alertas: string[];
}

export interface StatusMonitor {
  ultima_consulta_em: string | null;
  consultando: boolean;
  novas: number;
  ultimo_erro: string | null;
  ilegiveis: number;
}

/** `mes` no formato "AAAA-MM"; vazio = todas as competencias. */
export function listarNotasNacionais(tipo: TipoMonitor, mes: string): Promise<NotaNacional[]> {
  return apiFetch<NotaNacional[]>(`/api/monitor-nfse?tipo=${tipo}${mes ? `&competencia=${mes}-01` : ""}`);
}

export function obterStatusMonitor(): Promise<StatusMonitor> {
  return apiFetch<StatusMonitor>("/api/monitor-nfse/status");
}

export function pedirAtualizacaoMonitor(): Promise<StatusMonitor> {
  return apiFetchJson<StatusMonitor>("/api/monitor-nfse/atualizar", "POST", {});
}

export function urlXmlNotaNacional(id: string): string {
  return `/api/monitor-nfse/${id}/xml`;
}
