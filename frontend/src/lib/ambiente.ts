import type { EmpresaAtiva } from "../api/types";

export function nomeAmbiente(ambiente: string): string {
  return ambiente === "producao" ? "Produção" : "Homologação";
}

// Ambiente de cada documento que a empresa usa (NFS-e só se ela emite).
export function ambientesPorDocumento(empresa: EmpresaAtiva): Array<[string, string]> {
  const lista: Array<[string, string]> = [];
  if (empresa.emite_nfse) lista.push(["NFS-e", empresa.ambiente]);
  lista.push(["NF-e", empresa.ambiente_nfe ?? empresa.ambiente]);
  lista.push(["NFC-e", empresa.ambiente_nfce ?? empresa.ambiente]);
  return lista;
}
