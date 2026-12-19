// Dados ficticios para as capturas visuais -- nenhum dado real de cliente.
// Lavanderia de exemplo que vende pela maquininha Stone e emite NFS-e.

export const EMPRESA_ID = "11111111-1111-1111-1111-111111111111";

function base64url(obj: object): string {
  return Buffer.from(JSON.stringify(obj)).toString("base64url");
}

export const USUARIO_ID = "22222222-2222-2222-2222-222222222222";

export const TOKEN_FAKE = [
  base64url({ alg: "HS256", typ: "JWT" }),
  base64url({
    sub: USUARIO_ID,
    email: "operador@exemplo.com.br",
    eh_admin_plataforma: false,
    empresa_id: EMPRESA_ID,
    papel: "admin",
    exp: 4102444800,
  }),
  "assinatura-fake",
].join(".");

export const EMPRESAS_VINCULADAS = [
  { empresa_id: EMPRESA_ID, cnpj: "12345678000199", razao_social: "Lavanderia Exemplo Ltda", papel: "admin" },
  { empresa_id: "22222222-2222-2222-2222-222222222222", cnpj: "98765432000110", razao_social: "Clínica São José Ltda", papel: "operador" },
];

export const EMPRESA_DETALHE = {
  id: EMPRESA_ID,
  cnpj: "12345678000199",
  inscricao_municipal: "1234567",
  municipio_ibge: "1501402",
  local_prestacao_ibge: null,
  op_simp_nac: 3,
  regime_apuracao_sn: 1,
  codigo_tributacao: "141001",
  codigo_tributacao_municipal: null,
  cnae: "9601701",
  nbs_code: "126011000",
  aliquota_iss: 5,
  ibs_cbs_cst: null,
  ibs_cbs_classificacao: null,
  ibs_cbs_codigo_indicador_operacao: null,
  descricao_servico_padrao: "Servico de lavagem de roupa",
  emite_nfse: true,
  ambiente: "producao",
  ambiente_nfe: "producao",
  ambiente_nfce: "homologacao",
  certificado_valido_ate: "2027-08-14T00:00:00Z",
  razao_social: "Lavanderia Exemplo Ltda",
  logradouro: "Travessa Exemplo",
  numero: "100",
  complemento: null,
  bairro: "Nazare",
  cep: "66035000",
  provedor_emissao: "spedy",
  spedy_empresa_id: "spd_123",
  uf: "PA",
  crt: 1,
  inscricao_estadual: "151234567",
  nome_fantasia: "Lavanderia Exemplo",
  telefone: "9132220000",
  aliquota_credito_sn: "2.56",
  nfce_id_csc: "000001",
  nfce_csc_configurado: true,
};

const PRODUTOS_STONE = [
  ["Credito", "Credito", "Visa"],
  ["Debito Pre-pago", "Debito", "MasterCard"],
  ["Pix QRcode", "PIX", null],
  ["Debito", "Debito", "Elo"],
  ["Pix QRcode", "PIX", null],
  ["Credito", "Credito", "MasterCard"],
] as const;

const STATUS_SEQ = [
  "autorizada", "autorizada", "autorizada", "aguardando_emissao", "autorizada",
  "rejeitada", "autorizada", "pendente", "autorizada", "aguardando_emissao",
  "autorizada", "cancelada", "autorizada", "autorizada", "aguardando_emissao",
  "autorizada", "rejeitada", "autorizada", "autorizada", "autorizada",
  "autorizada", "pendente", "autorizada", "autorizada",
];

export const EMISSOES = STATUS_SEQ.map((status, i) => {
  const [produto, tipo, bandeira] = PRODUTOS_STONE[i % PRODUTOS_STONE.length];
  const dia = String(30 - Math.floor(i / 2)).padStart(2, "0");
  const valor = [13.99, 27.98, 15.99, 41.97, 13.99, 55.96][i % 6].toFixed(2);
  return {
    id: `e${String(i).padStart(4, "0")}`,
    origem: i % 7 === 3 ? "manual" : "csv",
    status,
    serie: "1",
    numero: status === "aguardando_emissao" ? null : 1532 - i,
    chave_acesso: null,
    tomador_cpf_cnpj: null,
    tomador_nome: null,
    descricao: `Servico de lavagem de roupa - Venda: ${dia}/11/2026`,
    valor,
    competencia: "2026-11-01",
    data_vencimento: `2026-11-${dia}`,
    produto,
    tipo_produto: tipo,
    bandeira,
    codigo_autorizacao: bandeira ? "UL7DED" : null,
    erros: status === "rejeitada"
      ? "E0160 - Contribuinte nao cadastrado no Simples Nacional para a competencia informada"
      : null,
    tentativas_reemissao: status === "rejeitada" ? 1 : 0,
    proxima_tentativa_em: null,
    ambiente: status === "aguardando_emissao" ? null : "producao",
  };
});

export const DASHBOARD = {
  competencia: "2026-11-01",
  total_notas: 1465,
  valor_total: "29484.56",
  por_status: [
    { chave: "autorizada", quantidade: 1442, valor: "29021.17" },
    { chave: "aguardando_emissao", quantidade: 12, valor: "241.88" },
    { chave: "pendente", quantidade: 8, valor: "151.92" },
    { chave: "rejeitada", quantidade: 3, valor: "69.59" },
  ],
  por_tipo_produto: [
    { chave: "PIX", quantidade: 704, valor: "13981.44" },
    { chave: "Debito", quantidade: 577, valor: "11873.21" },
    { chave: "Credito", quantidade: 184, valor: "3629.91" },
  ],
  por_bandeira: [
    { chave: null, quantidade: 704, valor: "13981.44" },
    { chave: "MasterCard", quantidade: 459, valor: "9384.10" },
    { chave: "Visa", quantidade: 267, valor: "5426.80" },
    { chave: "Elo", quantidade: 35, valor: "692.22" },
  ],
  serie_diaria: Array.from({ length: 30 }, (_, i) => {
    const fimDeSemana = [0, 6].includes(new Date(2026, 10, i + 1).getDay());
    const quantidade = Math.round((fimDeSemana ? 70 : 42) + Math.sin(i * 1.3) * 9);
    return {
      data: `2026-11-${String(i + 1).padStart(2, "0")}`,
      quantidade,
      valor: (quantidade * 20.13).toFixed(2),
    };
  }),
};

export const CLIENTES = [
  { nome: "Cliente nao identificado (importacao CSV)", cpf_cnpj: null, email: null, uf: null },
  {
    nome: "Hotel Exemplo Belem Ltda", cpf_cnpj: "11222333000144", email: "financeiro@hotelexemplo.com.br", uf: "PA",
    logradouro: "Avenida Visconde de Souza Franco", numero: "1500", bairro: "Umarizal",
  },
  { nome: "Clinica Exemplo de Saude", cpf_cnpj: "55666777000188", email: "contato@clinicaexemplo.com.br", uf: "PA" },
  { nome: "Maria Exemplo da Silva", cpf_cnpj: "12345678909", email: "maria@exemplo.com", uf: "PA" },
  { nome: "Restaurante Exemplo", cpf_cnpj: "99888777000166", email: null, uf: "PA" },
].map((c, i) => ({
  id: `c${i}`,
  telefone: null,
  inscricao_estadual: null,
  inscricao_municipal: null,
  logradouro: null,
  numero: null,
  complemento: null,
  bairro: null,
  municipio_ibge: c.uf ? "1501402" : null,
  cep: null,
  ativo: true,
  ...c,
}));

export const MODELOS = [
  { id: "m1", cliente_id: "c1", titulo: "Enxoval do hotel", texto: "Lavagem e passadoria de enxoval hoteleiro" },
  { id: "m2", cliente_id: null, titulo: "Lavagem avulsa", texto: "Servico de lavagem de roupa" },
];

export const PRODUTOS = [
  ["SAB-01", "Sabao liquido 5L", "34022000", "5102", "UN", "102", "8.90"],
  ["AMA-01", "Amaciante concentrado 2L", "38099190", "5102", "UN", "102", "12.50"],
  ["GAS-S10", "Oleo diesel S10", "27101921", "5656", "L", "500", "6.19"],
].map(([codigo, descricao, ncm, cfop, un, csosn, valor], i) => ({
  id: `p${i}`,
  codigo_interno: codigo,
  descricao,
  ncm,
  cfop_padrao: cfop,
  unidade: un,
  cst_icms: null,
  csosn_icms: csosn,
  valor_unitario_padrao: valor,
  eh_substituicao_tributaria: false,
  codigo_anp: codigo === "GAS-S10" ? "820101034" : null,
  descricao_anp: codigo === "GAS-S10" ? "OLEO DIESEL B S10 - COMUM" : null,
  percentual_biodiesel: codigo === "GAS-S10" ? "14.0000" : null,
  aliquota_ad_rem_icms: codigo === "GAS-S10" ? "1.1700" : null,
  origem: 0,
  gtin: codigo === "SAB-01" ? "7891234567895" : null,
  aliquota_icms: null,
  cst_pis: null,
  aliquota_pis: null,
  cst_cofins: null,
  aliquota_cofins: null,
  cest: codigo === "GAS-S10" ? "0601100" : null,
  unidade_tributavel: codigo === "GAS-S10" ? "KG" : null,
  fator_unidade_tributavel: codigo === "GAS-S10" ? "13.0000" : null,
  ativo: true,
}));

export const EMISSOES_NFE = [
  ["autorizada", 87, "c1"],
  ["autorizada", 86, "c2"],
  ["rejeitada", 85, "c4"],
  ["pendente", 88, "c1"],
  ["cancelada", 84, "c2"],
  ["erro_cancelamento", 83, "c3"],
  ["rejeitada", 82, "c3"],
].map(([status, numero, cliente], i) => ({
  id: `n${i}`,
  modelo: i === 1 ? 65 : 55,
  cliente_id: i === 1 ? null : cliente,
  status,
  serie: "1",
  numero,
  chave_acesso: ["autorizada", "cancelada", "erro_cancelamento"].includes(status as string)
    ? "15261112345678000199550010000000871000000871" : null,
  // n6 = uso denegado: rejeitada COM protocolo -- nao pode ser corrigida.
  protocolo_autorizacao: ["autorizada", "cancelada", "erro_cancelamento"].includes(status as string) || i === 6
    ? "115260000123456" : null,
  erros: status === "rejeitada"
    ? (i === 6 ? '[{"codigo": "301", "titulo": "Uso Denegado: Irregularidade fiscal do emitente"}]'
      : '[{"codigo": "778", "titulo": "Informado NCM inexistente"}]')
    : status === "erro_cancelamento" ? "Rejeicao 501: Prazo de cancelamento superior ao previsto na Legislacao" : null,
  tentativas_reemissao: 0,
  proxima_tentativa_em: null,
  justificativa_cancelamento: status === "erro_cancelamento" ? "Cliente desistiu da compra" : null,
  criado_em: `2026-11-${20 + i}T14:3${i}:00Z`,
  ambiente: "homologacao",
  natureza_operacao: "VENDA DE MERCADORIA",
  indicador_presenca: 1,
  modalidade_frete: 9,
  forma_pagamento: "17",
  informacoes_complementares: null,
  autorizada_em: status === "pendente" ? null : `2026-11-${20 + i}T14:3${i}:30Z`,
  protocolo_cancelamento: status === "cancelada" ? "115260000123999" : null,
  cancelada_em: status === "cancelada" ? "2026-11-24T15:00:00Z" : null,
  itens: [
    {
      id: `i${i}`,
      produto_id: "p0",
      quantidade: "10.0000",
      valor_unitario: "8.90",
      valor_total: "89.00",
      cfop: "5102",
      aliquota_interna_destino: null,
    },
  ],
}));

export const NUMERACAO = { serie: "1", proximo_numero: 1533 };
export const NUMERACAO_NFE = { serie: "1", proximo_numero: 89 };

export const PREVIA_IMPORTACAO = {
  total_notas: 1462,
  valor_total: "29419.60",
  ignoradas: {
    status_nao_aprovado: 0,
    totalmente_estornada: 1,
    linha_invalida: 0,
    ja_emitida_anteriormente: 2,
  },
};

const ITEM_RASCUNHO = {
  produto_id: "p0", quantidade: "5", valor_unitario_override: null, cfop_override: null, aliquota_interna_destino: null,
};

export const RASCUNHOS_NFE = [
  {
    id: "r1", modelo: 65, resumo: "NFC-e · 1 item · R$ 44,50",
    atualizado_em: "2026-12-10T13:00:00Z", atualizado_por_email: "operador@exemplo.com.br",
    dados: {
      cliente_id: null, itens: [ITEM_RASCUNHO], natureza_operacao: "VENDA DE MERCADORIA",
      indicador_presenca: 1, modalidade_frete: 9, forma_pagamento: "01", informacoes_complementares: "",
    },
  },
  {
    id: "r2", modelo: 55, resumo: "NF-e · 2 itens · R$ 120,30",
    atualizado_em: "2026-12-09T18:20:00Z", atualizado_por_email: "caixa@exemplo.com.br",
    dados: {
      cliente_id: "c1", itens: [ITEM_RASCUNHO, { ...ITEM_RASCUNHO, produto_id: "p1", quantidade: "6" }],
      natureza_operacao: "VENDA DE MERCADORIA", indicador_presenca: 9, modalidade_frete: 9,
      forma_pagamento: "17", informacoes_complementares: "",
    },
  },
];
