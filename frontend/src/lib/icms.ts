// Codigos de situacao tributaria do ICMS da NF-e (modelo 55).
// CST: regime normal (tabela CST do ICMS). CSOSN: Simples Nacional.

export interface CodigoIcms { codigo: string; descricao: string; }

export const CST_ICMS: CodigoIcms[] = [
  { codigo: "00", descricao: "Tributada integralmente" },
  { codigo: "02", descricao: "Tributação monofásica própria sobre combustíveis" },
  { codigo: "10", descricao: "Tributada e com cobrança do ICMS por substituição tributária" },
  { codigo: "15", descricao: "Tributação monofásica própria e com responsabilidade pela retenção sobre combustíveis" },
  { codigo: "20", descricao: "Com redução de base de cálculo" },
  { codigo: "30", descricao: "Isenta ou não tributada e com cobrança do ICMS por substituição tributária" },
  { codigo: "40", descricao: "Isenta" },
  { codigo: "41", descricao: "Não tributada" },
  { codigo: "50", descricao: "Suspensão" },
  { codigo: "51", descricao: "Diferimento" },
  { codigo: "53", descricao: "Tributação monofásica sobre combustíveis com recolhimento diferido" },
  { codigo: "60", descricao: "ICMS cobrado anteriormente por substituição tributária" },
  { codigo: "61", descricao: "Tributação monofásica sobre combustíveis cobrada anteriormente" },
  { codigo: "70", descricao: "Com redução de base de cálculo e cobrança do ICMS por substituição tributária" },
  { codigo: "90", descricao: "Outras" },
];

export const CSOSN_ICMS: CodigoIcms[] = [
  { codigo: "101", descricao: "Tributada pelo Simples Nacional com permissão de crédito" },
  { codigo: "102", descricao: "Tributada pelo Simples Nacional sem permissão de crédito" },
  { codigo: "103", descricao: "Isenção do ICMS no Simples Nacional para faixa de receita bruta" },
  { codigo: "201", descricao: "Tributada pelo Simples Nacional com permissão de crédito e com cobrança do ICMS por substituição tributária" },
  { codigo: "202", descricao: "Tributada pelo Simples Nacional sem permissão de crédito e com cobrança do ICMS por substituição tributária" },
  { codigo: "203", descricao: "Isenção do ICMS no Simples Nacional para faixa de receita bruta e com cobrança do ICMS por substituição tributária" },
  { codigo: "300", descricao: "Imune" },
  { codigo: "400", descricao: "Não tributada pelo Simples Nacional" },
  { codigo: "500", descricao: "ICMS cobrado anteriormente por substituição tributária ou por antecipação" },
  { codigo: "900", descricao: "Outros" },
];

// CSTs de tributacao monofasica (combustiveis): exigem a aliquota ad rem (R$ por litro).
export const CST_MONOFASICOS: string[] = ["02", "15", "53", "61"];
