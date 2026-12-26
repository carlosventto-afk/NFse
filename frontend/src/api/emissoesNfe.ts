import { apiFetch, apiFetchJson } from "./client";
import type { EmissaoNfe, StatusSefaz } from "./types";

export interface DadosItemNfe {
  produto_id: string;
  quantidade: string;
  valor_unitario_override: string | null;
  cfop_override: string | null;
  aliquota_interna_destino: string | null;
}

export interface DadosEmissaoNfe {
  // 55 = NF-e; 65 = NFC-e (cliente opcional).
  modelo: 55 | 65;
  cliente_id: string | null;
  itens: DadosItemNfe[];
  natureza_operacao: string;
  indicador_presenca: number;
  modalidade_frete: number;
  forma_pagamento: string;
  forma_pagamento_id?: string | null;
  informacoes_complementares: string;
  // Rascunho de onde a nota veio: a API o apaga junto com a criacao da nota.
  rascunho_id?: string | null;
}

function numeroOuNulo(valor: string | null): number | null {
  if (valor === null || valor.trim() === "") return null;
  return Number(valor.replace(",", "."));
}

export function listarEmissoesNfe(): Promise<EmissaoNfe[]> {
  return apiFetch<EmissaoNfe[]>("/api/emissoes-nfe");
}

export function obterEmissaoNfe(id: string): Promise<EmissaoNfe> {
  return apiFetch<EmissaoNfe>(`/api/emissoes-nfe/${id}`);
}

export function reenviarEmissaoNfe(id: string): Promise<EmissaoNfe> {
  return apiFetchJson<EmissaoNfe>(`/api/emissoes-nfe/${id}/reenviar`, "POST", {});
}

/** Corrige uma nota rejeitada: mesma serie/numero, volta para a fila. */
export function corrigirEmissaoNfe(id: string, dados: DadosEmissaoNfe): Promise<EmissaoNfe> {
  return apiFetchJson<EmissaoNfe>(`/api/emissoes-nfe/${id}`, "PUT", corpoEmissao(dados));
}

export function criarEmissaoNfe(dados: DadosEmissaoNfe): Promise<EmissaoNfe> {
  return apiFetchJson<EmissaoNfe>("/api/emissoes-nfe", "POST", corpoEmissao(dados));
}

function corpoEmissao(dados: DadosEmissaoNfe) {
  return {
    modelo: dados.modelo,
    cliente_id: dados.cliente_id,
    itens: dados.itens.map((item) => ({
      produto_id: item.produto_id,
      quantidade: Number(item.quantidade.replace(",", ".")),
      valor_unitario_override: numeroOuNulo(item.valor_unitario_override),
      cfop_override: item.cfop_override?.trim() || null,
      aliquota_interna_destino: numeroOuNulo(item.aliquota_interna_destino),
    })),
    natureza_operacao: dados.natureza_operacao,
    indicador_presenca: dados.indicador_presenca,
    modalidade_frete: dados.modalidade_frete,
    forma_pagamento: dados.forma_pagamento,
    forma_pagamento_id: dados.forma_pagamento_id ?? null,
    informacoes_complementares: dados.informacoes_complementares.trim() || null,
    rascunho_id: dados.rascunho_id ?? null,
  };
}

export function testarConexaoSefaz(modelo: 55 | 65 = 55): Promise<StatusSefaz> {
  return apiFetch<StatusSefaz>(`/api/emissoes-nfe/sefaz/status?modelo=${modelo}`);
}

export function urlXmlCancelamentoNfe(id: string): string {
  return `/api/emissoes-nfe/${id}/xml-cancelamento`;
}

export function cancelarEmissaoNfe(id: string, justificativa: string): Promise<EmissaoNfe> {
  return apiFetchJson<EmissaoNfe>(`/api/emissoes-nfe/${id}/cancelar`, "POST", { justificativa });
}

export function urlXmlNfe(id: string): string {
  return `/api/emissoes-nfe/${id}/xml`;
}

export function urlPdfNfe(id: string): string {
  return `/api/emissoes-nfe/${id}/pdf`;
}
