// Tabelas da NF-e usadas nas telas (códigos oficiais do leiaute 4.00).

export const UFS = [
  "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
  "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
];

export const REGIMES_CRT: Array<[string, string]> = [
  ["1", "Simples Nacional"],
  ["2", "Simples Nacional, acima do sublimite"],
  ["3", "Regime Normal (Lucro Presumido ou Real)"],
];

export const ORIGENS: Array<[number, string]> = [
  [0, "0 — Nacional"],
  [1, "1 — Estrangeira, importação direta"],
  [2, "2 — Estrangeira, comprada no mercado interno"],
  [3, "3 — Nacional, mais de 40% de conteúdo importado"],
  [4, "4 — Nacional, processo produtivo básico"],
  [5, "5 — Nacional, até 40% de conteúdo importado"],
  [6, "6 — Estrangeira, importação direta, sem similar nacional"],
  [7, "7 — Estrangeira, mercado interno, sem similar nacional"],
  [8, "8 — Nacional, mais de 70% de conteúdo importado"],
];

// CST de PIS/COFINS mais usados na venda (tabela da Receita).
export const CST_PIS_COFINS: Array<[string, string]> = [
  ["01", "01 — Tributável, alíquota básica"],
  ["02", "02 — Tributável, alíquota diferenciada"],
  ["04", "04 — Monofásica, revenda a alíquota zero"],
  ["06", "06 — Alíquota zero"],
  ["07", "07 — Isenta"],
  ["08", "08 — Sem incidência"],
  ["09", "09 — Com suspensão"],
  ["49", "49 — Outras operações de saída (Simples Nacional)"],
  ["99", "99 — Outras operações"],
];

export const PRESENCA: Array<[number, string]> = [
  [1, "Presencial, na loja"],
  [5, "Presencial, fora da loja"],
  [2, "Pela internet"],
  [3, "Por telefone"],
  [9, "Outro, não presencial"],
];

// NFC-e: só venda presencial ou entrega em domicílio.
export const PRESENCA_NFCE: Array<[number, string]> = [
  [1, "Presencial, na loja"],
  [4, "Entrega em domicílio"],
];

export const FRETE: Array<[number, string]> = [
  [9, "Sem frete"],
  [0, "Por conta de quem vende"],
  [1, "Por conta de quem compra"],
  [2, "Por conta de terceiros"],
];

// tBand: bandeira do cartão no grupo <card> da NF-e.
export const BANDEIRAS: Array<[string, string]> = [
  ["01", "Visa"], ["02", "Mastercard"], ["03", "American Express"], ["04", "Sorocred"],
  ["05", "Diners Club"], ["06", "Elo"], ["07", "Hipercard"], ["08", "Aura"], ["09", "Cabal"], ["99", "Outras"],
];

// tPag aceitos no cadastro de formas de pagamento (tabela da NF-e 4.00).
export const MEIOS_PAGAMENTO: Array<[string, string]> = [
  ["01", "Dinheiro"], ["02", "Cheque"], ["03", "Cartão de crédito"], ["04", "Cartão de débito"],
  ["05", "Crédito loja"], ["10", "Vale alimentação"], ["11", "Vale refeição"], ["12", "Vale presente"],
  ["13", "Vale combustível"], ["15", "Boleto bancário"], ["16", "Depósito bancário"], ["17", "PIX"],
  ["18", "Transferência bancária"], ["19", "Programa de fidelidade"], ["99", "Outros"],
];

export const PAGAMENTO: Array<[string, string]> = [
  ["17", "PIX"],
  ["01", "Dinheiro"],
  ["03", "Cartão de crédito"],
  ["04", "Cartão de débito"],
  ["15", "Boleto bancário"],
  ["16", "Depósito bancário"],
  ["18", "Transferência bancária"],
  ["05", "Crédito loja"],
  ["02", "Cheque"],
  ["99", "Outros"],
];
