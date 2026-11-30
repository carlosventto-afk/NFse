import { apiFetch, apiFetchJson } from "./client";
import type { Produto, ProdutoForm } from "./types";

export function listarProdutos(): Promise<Produto[]> {
  return apiFetch<Produto[]>("/api/produtos");
}

export function criarProduto(dados: ProdutoForm): Promise<Produto> {
  return apiFetchJson<Produto>("/api/produtos", "POST", dados);
}

export function atualizarProduto(id: string, dados: ProdutoForm & { ativo: boolean }): Promise<Produto> {
  return apiFetchJson<Produto>(`/api/produtos/${id}`, "PUT", dados);
}

export function excluirProduto(id: string): Promise<void> {
  return apiFetch<void>(`/api/produtos/${id}`, { method: "DELETE" });
}
