import type { DadosItemNfe } from "./emissoesNfe";

export interface TokenOut {
  access_token: string;
  token_type: string;
}

export interface EmpresaVinculada {
  empresa_id: string;
  cnpj: string;
  razao_social: string | null;
  papel: "admin" | "operador";
}

export interface Cliente {
  id: string;
  cpf_cnpj: string | null;
  nome: string;
  email: string | null;
  telefone: string | null;
  inscricao_estadual: string | null;
  inscricao_municipal: string | null;
  logradouro: string | null;
  numero: string | null;
  complemento: string | null;
  bairro: string | null;
  municipio_ibge: string | null;
  uf: string | null;
  cep: string | null;
  ativo: boolean;
}

export type ClienteForm = Omit<Cliente, "id" | "ativo"> & { ativo?: boolean };

export interface ModeloDescricao {
  id: string;
  cliente_id: string | null;
  titulo: string;
  texto: string;
}

export type ModeloDescricaoForm = Omit<ModeloDescricao, "id">;

export interface Emissao {
  id: string;
  origem: string;
  status: string;
  serie: string | null;
  numero: number | null;
  chave_acesso: string | null;
  tomador_cpf_cnpj: string | null;
  tomador_nome: string | null;
  descricao: string;
  valor: string;
  competencia: string;
  data_vencimento: string | null;
  produto: string | null;
  tipo_produto: string | null;
  bandeira: string | null;
  codigo_autorizacao: string | null;
  erros: string | null;
  tentativas_reemissao: number;
  proxima_tentativa_em: string | null;
  ambiente: string | null;
}

export interface Produto {
  id: string;
  codigo_interno: string;
  descricao: string;
  ncm: string;
  cfop_padrao: string;
  unidade: string;
  cst_icms: string | null;
  csosn_icms: string | null;
  valor_unitario_padrao: string | null;
  eh_substituicao_tributaria: boolean;
  // Combustivel (NF-e grupo "comb"): codigo_anp e descricao_anp so valem juntos.
  codigo_anp: string | null;
  descricao_anp: string | null;
  percentual_biodiesel: string | null;
  aliquota_ad_rem_icms: string | null;
  // Tributação do item na NF-e.
  origem: number;
  gtin: string | null;
  aliquota_icms: string | null;
  cst_pis: string | null;
  aliquota_pis: string | null;
  cst_cofins: string | null;
  aliquota_cofins: string | null;
  // CEST (7 dígitos) e unidade de tributação diferente da de venda (botijão: vendido em UN, tributado em KG).
  cest: string | null;
  unidade_tributavel: string | null;
  fator_unidade_tributavel: string | null;
  ativo: boolean;
}

export type ProdutoForm = Omit<Produto, "id" | "ativo"> & { ativo?: boolean };

export interface ItemEmissaoNfe {
  id: string;
  produto_id: string;
  quantidade: string;
  valor_unitario: string;
  valor_total: string;
  cfop: string;
  aliquota_interna_destino: string | null;
}

export interface EmissaoNfe {
  id: string;
  modelo: 55 | 65;
  cliente_id: string | null;
  status: string;
  serie: string;
  numero: number;
  chave_acesso: string | null;
  protocolo_autorizacao: string | null;
  erros: string | null;
  tentativas_reemissao: number;
  proxima_tentativa_em: string | null;
  justificativa_cancelamento: string | null;
  criado_em: string;
  ambiente: string | null;
  natureza_operacao: string;
  indicador_presenca: number;
  modalidade_frete: number;
  forma_pagamento: string;
  nome_pagamento: string | null;
  cnpj_credenciadora: string | null;
  bandeira_pagamento: string | null;
  informacoes_complementares: string | null;
  autorizada_em: string | null;
  protocolo_cancelamento: string | null;
  cancelada_em: string | null;
  itens: ItemEmissaoNfe[];
}

export interface Municipio {
  codigo: string;
  nome: string;
  uf: string;
}

export interface StatusSefaz {
  em_operacao: boolean;
  ambiente: string;
  autorizador: string;
  codigo: string | null;
  mensagem: string;
}

export interface ExclusaoLoteResultado {
  excluidas: number;
  puladas: number;
}

export interface EmissaoLoteResultado {
  emitidas: number;
  puladas: number;
}

export interface GrupoResumo {
  chave: string | null;
  quantidade: number;
  valor: string;
}

export interface PontoSerieDiaria {
  data: string;
  quantidade: number;
  valor: string;
}

export interface DashboardResumo {
  competencia: string;
  total_notas: number;
  valor_total: string;
  por_status: GrupoResumo[];
  por_tipo_produto: GrupoResumo[];
  por_bandeira: GrupoResumo[];
  serie_diaria: PontoSerieDiaria[];
}

export interface ResultadoImportacaoCsv {
  total_notas: number;
  valor_total: string;
  ignoradas: {
    status_nao_aprovado: number;
    totalmente_estornada: number;
    linha_invalida: number;
    ja_emitida_anteriormente: number;
  };
}

export interface ConviteOut {
  id: string;
  email: string;
  empresa_id: string | null;
  papel: string | null;
  expira_em: string;
}

export interface EmpresaCriada {
  id: string;
  cnpj: string;
  ambiente: string;
}

export interface Numeracao {
  serie: string;
  proximo_numero: number;
}

/** O minimo da empresa ativa (GET /api/empresas/ativa), aberto a operador. */
export interface EmpresaAtiva {
  cnpj: string;
  razao_social: string | null;
  // `ambiente` é o da NFS-e; NF-e e NFC-e têm o seu.
  ambiente: string;
  ambiente_nfe: string;
  ambiente_nfce: string;
  emite_nfse: boolean;
  emite_nfe: boolean;
  emite_nfce: boolean;
}

export interface EmpresaResumo {
  id: string;
  cnpj: string;
  razao_social: string | null;
}

export interface Plano {
  id: string;
  nome: string;
  limite_empresas: number;
}

export interface EmpresaDetalhe {
  id: string;
  cnpj: string;
  inscricao_municipal: string | null;
  municipio_ibge: string;
  local_prestacao_ibge: string | null;
  op_simp_nac: number;
  regime_apuracao_sn: number | null;
  codigo_tributacao: string;
  codigo_tributacao_municipal: string | null;
  cnae: string | null;
  nbs_code: string | null;
  aliquota_iss: number | null;
  ibs_cbs_cst: number | null;
  ibs_cbs_classificacao: number | null;
  ibs_cbs_codigo_indicador_operacao: string | null;
  descricao_servico_padrao: string;
  emite_nfse: boolean;
  ambiente: string;
  ambiente_nfe: string;
  ambiente_nfce: string;
  certificado_valido_ate: string;
  razao_social: string | null;
  logradouro: string | null;
  numero: string | null;
  complemento: string | null;
  bairro: string | null;
  cep: string | null;
  provedor_emissao: string;
  spedy_empresa_id: string | null;
  uf: string | null;
  crt: number | null;
  inscricao_estadual: string | null;
  nome_fantasia: string | null;
  telefone: string | null;
  aliquota_credito_sn: string | null;
  nfce_id_csc: string | null;
  nfce_csc_configurado: boolean;
}

// Estado do formulario de Emitir NF-e/NFC-e guardado num rascunho. O backend
// nao interpreta: quem valida e a emissao.
// Forma de pagamento cadastrada pela empresa (tPag + dados do cartão).
export interface FormaPagamento {
  id: string;
  nome: string;
  codigo_tpag: string;
  cnpj_credenciadora: string | null;
  bandeira: string | null;
  ativo: boolean;
}

export type FormaPagamentoForm = Omit<FormaPagamento, "id" | "ativo">;

export interface DadosFormNfe {
  cliente_id: string | null;
  itens: DadosItemNfe[];
  natureza_operacao: string;
  indicador_presenca: number;
  modalidade_frete: number;
  forma_pagamento: string;
  // Forma cadastrada escolhida (opcional: rascunhos antigos só têm o código).
  forma_pagamento_id?: string | null;
  // Só ao corrigir nota: nome da forma usada, para reselecionar a mesma.
  nome_pagamento?: string | null;
  informacoes_complementares: string;
}

export interface RascunhoNfeResumo {
  id: string;
  modelo: 55 | 65;
  resumo: string;
  atualizado_em: string;
  atualizado_por_email: string;
}

export interface RascunhoNfe extends RascunhoNfeResumo {
  dados: DadosFormNfe;
}

// Pedido de serviço (NFS-e aguardando aprovação) vindo de CSV/Stone.
export interface PedidoServico {
  id: string;
  status: string;
  valor: string;
  descricao: string | null;
  data_vencimento: string | null;
  competencia: string | null;
  produto: string | null;
  tipo_produto: string | null;
  bandeira: string | null;
  codigo_autorizacao: string | null;
  stone_charge_id: string | null;
  cliente_id: string | null;
  cliente_nome: string | null;
  criada_em: string;
}

export type ModoEmissao = "manual" | "automatico";

export interface ResultadoLote {
  processadas: number;
  puladas: number;
}
