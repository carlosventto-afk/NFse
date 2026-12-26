import { apiFetch, apiFetchJson } from "./client";
import type { FormaPagamento, FormaPagamentoForm } from "./types";

export function listarFormasPagamento(): Promise<FormaPagamento[]> {
  return apiFetch<FormaPagamento[]>("/api/formas-pagamento");
}

export function criarFormaPagamento(dados: FormaPagamentoForm): Promise<FormaPagamento> {
  return apiFetchJson<FormaPagamento>("/api/formas-pagamento", "POST", dados);
}

export function atualizarFormaPagamento(
  id: string, dados: FormaPagamentoForm & { ativo: boolean },
): Promise<FormaPagamento> {
  return apiFetchJson<FormaPagamento>(`/api/formas-pagamento/${id}`, "PUT", dados);
}
