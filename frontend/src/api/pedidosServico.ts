import { apiFetch, apiFetchJson } from "./client";
import type { ModoEmissao, PedidoServico, ResultadoLote } from "./types";

/** Evento de window disparado quando a fila de pedidos muda (atualiza o contador do menu). */
export const EVENTO_PEDIDOS = "pedidos-servico:alterado";

const BASE = "/api/pedidos-servico";

export function listarPedidos(status: "aguardando" | "recusado"): Promise<PedidoServico[]> {
  return apiFetch<PedidoServico[]>(`${BASE}?status=${status}`);
}

export function atualizarPedido(
  id: string, dados: { cliente_id?: string | null; descricao?: string },
): Promise<PedidoServico> {
  return apiFetchJson<PedidoServico>(`${BASE}/${id}`, "PATCH", dados);
}

export const aprovarPedidos = (ids: string[]) => apiFetchJson<ResultadoLote>(`${BASE}/aprovar`, "POST", { ids });
export const recusarPedidos = (ids: string[]) => apiFetchJson<ResultadoLote>(`${BASE}/recusar`, "POST", { ids });
export const reabrirPedidos = (ids: string[]) => apiFetchJson<ResultadoLote>(`${BASE}/reabrir`, "POST", { ids });

export function obterConfiguracao(): Promise<{ modo_emissao: ModoEmissao }> {
  return apiFetch(`${BASE}/configuracao`);
}

export function salvarConfiguracao(modo: ModoEmissao): Promise<{ modo_emissao: ModoEmissao }> {
  return apiFetchJson(`${BASE}/configuracao`, "PUT", { modo_emissao: modo });
}
