import type { EmpresaAtiva } from "../api/types";

export function nomeAmbiente(ambiente: string): string {
  return ambiente === "producao" ? "Produção" : "Homologação";
}

// Ambiente de cada documento que a empresa de fato usa: NFS-e se tem os dados
// de serviço, NF-e se tem inscrição estadual, NFC-e se tem o CSC. Empresa que
// ainda não usa nenhum: vale o ambiente geral.
export function ambientesPorDocumento(empresa: EmpresaAtiva): Array<[string, string]> {
  const lista: Array<[string, string]> = [];
  if (empresa.emite_nfse) lista.push(["NFS-e", empresa.ambiente]);
  if (empresa.emite_nfe) lista.push(["NF-e", empresa.ambiente_nfe ?? empresa.ambiente]);
  if (empresa.emite_nfce) lista.push(["NFC-e", empresa.ambiente_nfce ?? empresa.ambiente]);
  return lista.length > 0 ? lista : [["Notas", empresa.ambiente]];
}
