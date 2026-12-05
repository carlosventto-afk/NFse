// Formatos brasileiros para tudo que aparece na tela. A API devolve valor
// como string decimal ("29484.56") e data como ISO ("2026-11-30"); a tela
// mostra "R$ 29.484,56" e "30/11/2026".

const MOEDA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const INTEIRO = new Intl.NumberFormat("pt-BR");
const MES_ANO = new Intl.DateTimeFormat("pt-BR", { month: "long", year: "numeric", timeZone: "UTC" });

export function formatarMoeda(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === "") return "—";
  const numero = typeof valor === "number" ? valor : Number(valor);
  return Number.isFinite(numero) ? MOEDA.format(numero) : "—";
}

export function formatarInteiro(valor: number): string {
  return INTEIRO.format(valor);
}

export function formatarData(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [ano, mes, dia] = iso.slice(0, 10).split("-");
  return dia && mes && ano ? `${dia}/${mes}/${ano}` : iso;
}

/** "2026-11" ou "2026-11-01" -> "novembro de 2026" */
export function formatarMesAno(iso: string): string {
  const [ano, mes] = iso.split("-").map(Number);
  return MES_ANO.format(new Date(Date.UTC(ano, mes - 1, 1)));
}

export function formatarDocumento(doc: string | null | undefined): string {
  if (!doc) return "—";
  const digitos = doc.replace(/\D/g, "");
  if (digitos.length === 14) {
    return digitos.replace(/(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})/, "$1.$2.$3/$4-$5");
  }
  if (digitos.length === 11) {
    return digitos.replace(/(\d{3})(\d{3})(\d{3})(\d{2})/, "$1.$2.$3-$4");
  }
  return doc;
}

/** Os ultimos `quantidade` meses, do mais recente pro mais antigo, como "AAAA-MM". */
export function ultimosMeses(quantidade: number, referencia = new Date()): string[] {
  return Array.from({ length: quantidade }, (_, i) => {
    const data = new Date(referencia.getFullYear(), referencia.getMonth() - i, 1);
    return `${data.getFullYear()}-${String(data.getMonth() + 1).padStart(2, "0")}`;
  });
}

export function plural(quantidade: number, singular: string, pluralForma: string): string {
  return `${formatarInteiro(quantidade)} ${quantidade === 1 ? singular : pluralForma}`;
}
