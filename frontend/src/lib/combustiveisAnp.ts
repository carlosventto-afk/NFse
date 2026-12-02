// Combustiveis com codigo de produto da ANP, para a NF-e (grupo "comb").
// Fontes: tabela de produtos ANP/SIMP e Tabela de Combustiveis Sujeitos a
// Tributacao Monofasica do Portal Nacional da NF-e, consultadas em 02/12/2026.
// ESSA TABELA MUDA COM O TEMPO: revisar periodicamente contra as fontes.
//
// A `descricao` e o texto oficial do SIMP e vai para a API EXATAMENTE como esta
// (acentos e hifen cercado de espacos no diesel): a SEFAZ compara com a tabela dela.
// Nao reformatar, nao normalizar caixa nem acentuacao.

export interface CombustivelAnp {
  codigo: string;          // codigo do produto na ANP (9 digitos)
  descricao: string;       // descricao oficial da ANP/SIMP
  monofasico: boolean;     // sujeito a tributacao monofasica do ICMS
  pedePbio: boolean;       // NF-e pede o percentual de biodiesel (pBio)
  pbioSugerido: string | null; // valor sugerido (so gasolina C); diesel: usuario informa
}

export const COMBUSTIVEIS_ANP: CombustivelAnp[] = [
  { codigo: "320102001", descricao: "GASOLINA C COMUM", monofasico: true, pedePbio: true, pbioSugerido: "32" },
  { codigo: "320102002", descricao: "GASOLINA C COMUM ADITIVADA", monofasico: true, pedePbio: true, pbioSugerido: "32" },
  { codigo: "320102003", descricao: "GASOLINA C PREMIUM", monofasico: true, pedePbio: true, pbioSugerido: "25" },
  { codigo: "320102005", descricao: "GASOLINA C PREMIUM ADITIVADA", monofasico: true, pedePbio: true, pbioSugerido: "25" },
  { codigo: "810101001", descricao: "ETANOL HIDRATADO COMUM", monofasico: false, pedePbio: false, pbioSugerido: null },
  { codigo: "810101002", descricao: "ETANOL HIDRATADO ADITIVADO", monofasico: false, pedePbio: false, pbioSugerido: null },
  { codigo: "820101034", descricao: "ÓLEO DIESEL B S10 - COMUM", monofasico: true, pedePbio: true, pbioSugerido: null },
  { codigo: "820101033", descricao: "ÓLEO DIESEL B S10 - ADITIVADO", monofasico: true, pedePbio: true, pbioSugerido: null },
  { codigo: "820101012", descricao: "ÓLEO DIESEL B S500 - COMUM", monofasico: true, pedePbio: true, pbioSugerido: null },
  { codigo: "820101013", descricao: "ÓLEO DIESEL B S500 - ADITIVADO", monofasico: true, pedePbio: true, pbioSugerido: null },
  { codigo: "210203001", descricao: "GLP", monofasico: true, pedePbio: false, pbioSugerido: null },
  { codigo: "220101005", descricao: "GÁS NATURAL VEICULAR", monofasico: false, pedePbio: false, pbioSugerido: null },
];

// Valor do <select> para combustivel fora da lista (codigo e descricao digitados a mao).
export const COMBUSTIVEL_OUTRO = "outro";
