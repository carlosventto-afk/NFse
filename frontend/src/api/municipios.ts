import { apiFetch } from "./client";
import type { Municipio } from "./types";

export function buscarMunicipios(busca: string, uf?: string): Promise<Municipio[]> {
  const params = new URLSearchParams({ busca });
  if (uf) params.set("uf", uf);
  return apiFetch<Municipio[]>(`/api/municipios?${params}`);
}

export async function obterMunicipio(codigo: string): Promise<Municipio | null> {
  const lista = await apiFetch<Municipio[]>(`/api/municipios?codigo=${encodeURIComponent(codigo)}`);
  return lista[0] ?? null;
}
