import { apiFetch, apiFetchJson } from "./client";

const BASE = "/api/documentos-entrada";

export interface ConfigEntrada {
  ativa: boolean;
  dias_guarda: number;
  dias_pos_envio: number;
}

export interface DestinatarioEntrada {
  id: string;
  email: string;
  confirmado: boolean;
}

export interface ResumoEntrada {
  coletados: number;
  aguardando_prazo: number;
  enviados: number;
  excluidos: number;
  com_erro: number;
  sem_xml_completo: number;
}

export interface DocumentoEntrada {
  id: string;
  tipo: "nfe" | "cte";
  chave_acesso: string;
  emitente_cnpj: string | null;
  emitente_nome: string | null;
  valor: string | null;
  emitida_em: string | null;
  cancelada: boolean;
  situacao_xml: "resumo" | "completo" | "sem_xml_completo";
  recebido_em: string;
  enviado_em: string | null;
  excluir_em: string | null;
  excluido_em: string | null;
  envio_erro: string | null;
  ciencia_erro: string | null;
}

export interface PaginaDocumentosEntrada {
  total: number;
  pagina: number;
  itens: DocumentoEntrada[];
}

export const obterConfigEntrada = () => apiFetch<ConfigEntrada>(`${BASE}/config`);
export const salvarConfigEntrada = (config: ConfigEntrada) => apiFetchJson<ConfigEntrada>(`${BASE}/config`, "PUT", config);
export interface ColetaEntrada {
  tipo: "nfe" | "cte";
  ultima_consulta_em: string | null;
  proxima_consulta_em: string;
  ultimo_erro: string | null;
}

export const obterColetaEntrada = () => apiFetch<ColetaEntrada[]>(`${BASE}/coleta`);
export const obterResumoEntrada = () => apiFetch<ResumoEntrada>(`${BASE}/resumo`);

export const listarDestinatariosEntrada = () => apiFetch<DestinatarioEntrada[]>(`${BASE}/destinatarios`);
export const adicionarDestinatarioEntrada = (email: string) =>
  apiFetchJson<DestinatarioEntrada>(`${BASE}/destinatarios`, "POST", { email });
export const removerDestinatarioEntrada = (id: string) =>
  apiFetch<void>(`${BASE}/destinatarios/${id}`, { method: "DELETE" });
export const confirmarDestinatarioEntrada = (token: string) =>
  apiFetchJson<{ confirmado: boolean }>(`${BASE}/destinatarios/confirmar`, "POST", { token });

export function listarDocumentosEntrada(filtros: { tipo?: string; situacao?: string; pagina?: number }) {
  const parametros = new URLSearchParams();
  if (filtros.tipo) parametros.set("tipo", filtros.tipo);
  if (filtros.situacao) parametros.set("situacao", filtros.situacao);
  if (filtros.pagina) parametros.set("pagina", String(filtros.pagina));
  const consulta = parametros.toString();
  return apiFetch<PaginaDocumentosEntrada>(`${BASE}${consulta ? `?${consulta}` : ""}`);
}

export const reenviarDocumentoEntrada = (id: string) =>
  apiFetch<void>(`${BASE}/${id}/reenviar`, { method: "POST" });
