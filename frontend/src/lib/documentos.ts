import type { EmpresaAtiva } from "../api/types";

export type Documento = "nfse" | "nfe" | "nfce";

export const ROTULOS_DOCUMENTO: Record<Documento, string> = { nfse: "NFS-e", nfe: "NF-e", nfce: "NFC-e" };

const ORDEM: Documento[] = ["nfse", "nfe", "nfce"];

/** Documentos que a empresa usa. Sem os dados da empresa (carregando ou
 * falha) mostra os tres: melhor uma aba a mais que esconder notas. */
export function documentosDisponiveis(
  empresa: Pick<EmpresaAtiva, "emite_nfse" | "emite_nfe" | "emite_nfce"> | null,
): Documento[] {
  if (!empresa) return ORDEM;
  const lista = ORDEM.filter((d) => ({ nfse: empresa.emite_nfse, nfe: empresa.emite_nfe, nfce: empresa.emite_nfce })[d]);
  // Empresa sem nenhum documento configurado ainda: a NFS-e e o ponto de partida.
  return lista.length ? lista : ["nfse"];
}

export function documentoAtivo(param: string | null, disponiveis: Documento[]): Documento {
  return disponiveis.find((d) => d === param) ?? disponiveis[0];
}
