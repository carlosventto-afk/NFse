import { apiFetch, apiFetchJson } from "./client";
import type { EmpresaAtiva, EmpresaCriada, EmpresaDetalhe, EmpresaResumo, Numeracao } from "./types";

export interface DadosEmpresaForm {
  cnpj: string;
  inscricao_municipal: string;
  municipio_ibge: string;
  local_prestacao_ibge: string;
  op_simp_nac: string;
  regime_apuracao_sn: string;
  codigo_tributacao: string;
  codigo_tributacao_municipal: string;
  cnae: string;
  nbs_code: string;
  aliquota_iss: string;
  ibs_cbs_cst: string;
  ibs_cbs_classificacao: string;
  ibs_cbs_codigo_indicador_operacao: string;
  descricao_servico_padrao: string;
  // "true"/"false": empresa só de NF-e/NFC-e deixa os dados de serviço vazios.
  emite_nfse: string;
  ambiente: string;
  senha_certificado: string;
  titular_email: string;
  provedor_emissao: string;
  razao_social: string;
  logradouro: string;
  numero: string;
  complemento: string;
  bairro: string;
  cep: string;
}

// Emitente da NF-e: só existem na edição (a criação continua com o mínimo da NFS-e).
export interface DadosNfeEmpresa {
  // Ambiente próprio de cada modelo (o `ambiente` do formulário é o da NFS-e).
  ambiente_nfe: string;
  ambiente_nfce: string;
  uf: string;
  crt: string;
  inscricao_estadual: string;
  nome_fantasia: string;
  telefone: string;
  aliquota_credito_sn: string;
  // NFC-e: o CSC só é enviado quando digitado; vazio mantém o já salvo.
  nfce_id_csc: string;
  nfce_csc: string;
}

export type DadosEdicaoEmpresa = Omit<DadosEmpresaForm, "titular_email"> & DadosNfeEmpresa;

export function criarEmpresa(dados: DadosEmpresaForm, pfx: File): Promise<EmpresaCriada> {
  const formulario = new FormData();
  const dadosLimpos = { ...dados, cnpj: dados.cnpj.replace(/\D/g, "") };
  Object.entries(dadosLimpos).forEach(([chave, valor]) => formulario.append(chave, valor));
  formulario.append("pfx", pfx);
  return apiFetch<EmpresaCriada>("/api/empresas", { method: "POST", body: formulario });
}

export function obterEmpresaAtiva(): Promise<EmpresaAtiva> {
  return apiFetch<EmpresaAtiva>("/api/empresas/ativa");
}

export function obterMinhaEmpresa(): Promise<EmpresaDetalhe> {
  return apiFetch<EmpresaDetalhe>("/api/empresas/mim");
}

export function listarTodasEmpresas(): Promise<EmpresaResumo[]> {
  return apiFetch<EmpresaResumo[]>("/api/empresas");
}

export function vincularUsuarioAEmpresa(empresaId: string, email: string, papel: string): Promise<void> {
  return apiFetchJson<void>(`/api/empresas/${empresaId}/vincular-usuario`, "POST", { email, papel });
}

export function editarEmpresa(
  dados: DadosEdicaoEmpresa, pfx: File | null, forcarReprovisionamentoSpedy = false,
): Promise<EmpresaDetalhe> {
  const formulario = new FormData();
  const dadosLimpos = { ...dados, cnpj: dados.cnpj.replace(/\D/g, "") };
  Object.entries(dadosLimpos).forEach(([chave, valor]) => {
    // crt é inteiro no backend: vazio não pode ir como "" (seria 422).
    if (chave === "crt" && !valor) return;
    formulario.append(chave, valor);
  });
  if (pfx) {
    formulario.append("pfx", pfx);
  }
  if (forcarReprovisionamentoSpedy) {
    formulario.append("forcar_reprovisionamento_spedy", "true");
  }
  return apiFetch<EmpresaDetalhe>("/api/empresas/mim", { method: "PUT", body: formulario });
}

export function obterNumeracao(): Promise<Numeracao> {
  return apiFetch<Numeracao>("/api/empresas/numeracao");
}

export function definirNumeracao(dados: Numeracao): Promise<Numeracao> {
  return apiFetchJson<Numeracao>("/api/empresas/numeracao", "PUT", dados);
}

export function obterNumeracaoNfe(): Promise<Numeracao> {
  return apiFetch<Numeracao>("/api/empresas/numeracao-nfe");
}

export function definirNumeracaoNfe(dados: Numeracao): Promise<Numeracao> {
  return apiFetchJson<Numeracao>("/api/empresas/numeracao-nfe", "PUT", dados);
}

export function obterNumeracaoNfce(): Promise<Numeracao> {
  return apiFetch<Numeracao>("/api/empresas/numeracao-nfce");
}

export function definirNumeracaoNfce(dados: Numeracao): Promise<Numeracao> {
  return apiFetchJson<Numeracao>("/api/empresas/numeracao-nfce", "PUT", dados);
}
