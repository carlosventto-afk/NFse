import { apiFetch, apiFetchJson } from "./client";

export interface SituacaoNfstock {
  configurado: boolean;
  ativo_desde: string | null;
  pendentes: number;
  enviadas: number;
  confirmadas: number;
  com_erro: number;
}

export const obterNfstock = () => apiFetch<SituacaoNfstock>("/api/empresas/nfstock");

export const salvarTokenNfstock = (token: string) =>
  apiFetchJson<SituacaoNfstock>("/api/empresas/nfstock", "PUT", { token });

export const desligarNfstock = () =>
  apiFetch<SituacaoNfstock>("/api/empresas/nfstock", { method: "DELETE" });

export const reenviarNfstockComErro = () =>
  apiFetch<SituacaoNfstock>("/api/empresas/nfstock/reenviar", { method: "POST" });

export const enviarHistoricoNfstock = (desde: string | null) =>
  apiFetchJson<SituacaoNfstock>("/api/empresas/nfstock/historico", "POST", { desde });
