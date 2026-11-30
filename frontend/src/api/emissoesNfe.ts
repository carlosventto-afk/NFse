import { apiFetch, apiFetchJson } from "./client";
import type { EmissaoNfe } from "./types";

export interface DadosItemNfe {
  produto_id: string;
  quantidade: string;
  valor_unitario_override: string | null;
  cfop_override: string | null;
  aliquota_interna_destino: string | null;
}

export interface DadosEmissaoNfe {
  cliente_id: string;
  itens: DadosItemNfe[];
}

function numeroOuNulo(valor: string | null): number | null {
  if (valor === null || valor.trim() === "") return null;
  return Number(valor.replace(",", "."));
}

export function listarEmissoesNfe(): Promise<EmissaoNfe[]> {
  return apiFetch<EmissaoNfe[]>("/api/emissoes-nfe");
}

export function criarEmissaoNfe(dados: DadosEmissaoNfe): Promise<EmissaoNfe> {
  return apiFetchJson<EmissaoNfe>("/api/emissoes-nfe", "POST", {
    cliente_id: dados.cliente_id,
    itens: dados.itens.map((item) => ({
      produto_id: item.produto_id,
      quantidade: Number(item.quantidade.replace(",", ".")),
      valor_unitario_override: numeroOuNulo(item.valor_unitario_override),
      cfop_override: item.cfop_override?.trim() || null,
      aliquota_interna_destino: numeroOuNulo(item.aliquota_interna_destino),
    })),
  });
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
