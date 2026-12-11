import { apiFetch, apiFetchJson } from "./client";
import type { DadosFormNfe, RascunhoNfe, RascunhoNfeResumo } from "./types";

export function listarRascunhosNfe(modelo?: 55 | 65): Promise<RascunhoNfeResumo[]> {
  return apiFetch<RascunhoNfeResumo[]>(modelo ? `/api/rascunhos-nfe?modelo=${modelo}` : "/api/rascunhos-nfe");
}

export function obterRascunhoNfe(id: string): Promise<RascunhoNfe> {
  return apiFetch<RascunhoNfe>(`/api/rascunhos-nfe/${id}`);
}

export function criarRascunhoNfe(modelo: 55 | 65, dados: DadosFormNfe, resumo: string): Promise<RascunhoNfe> {
  return apiFetchJson<RascunhoNfe>("/api/rascunhos-nfe", "POST", { modelo, dados, resumo });
}

export function atualizarRascunhoNfe(
  id: string, modelo: 55 | 65, dados: DadosFormNfe, resumo: string,
): Promise<RascunhoNfe> {
  return apiFetchJson<RascunhoNfe>(`/api/rascunhos-nfe/${id}`, "PUT", { modelo, dados, resumo });
}

export function excluirRascunhoNfe(id: string): Promise<void> {
  return apiFetch<void>(`/api/rascunhos-nfe/${id}`, { method: "DELETE" });
}
