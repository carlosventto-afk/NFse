/** Texto legivel do campo `erros` de uma nota. A API grava uma lista JSON
 * [{codigo, titulo}]; notas antigas podem ter texto livre, mostrado como veio. */
export function textoErros(erros: string | null): string {
  if (!erros) return "";
  try {
    const lista = JSON.parse(erros);
    if (Array.isArray(lista)) {
      return lista
        .map((e) => (e && typeof e === "object" ? [e.codigo, e.titulo ?? e.descricao].filter(Boolean).join(": ") : String(e)))
        .join("; ");
    }
  } catch {
    // texto livre
  }
  return erros;
}

/** Codigos da lista JSON de `erros` (vazio para texto livre). */
export function codigosErro(erros: string | null): string[] {
  try {
    const lista = JSON.parse(erros ?? "[]");
    return Array.isArray(lista) ? lista.map((e) => String(e?.codigo ?? "")) : [];
  } catch {
    return [];
  }
}

// Recusas em que a SEFAZ pode ja ter autorizado a chave gravada: corrigir os
// dados e recusado pela API; so "Reenviar agora" (consulta antes) e seguro.
const CODIGOS_ESTADO_INCERTO = new Set([
  "TRANSPORTE", "CONSULTA_NFE", "CONSULTA_INCONCLUSIVA", "AMBIENTE_DESCONHECIDO", "CHAVE_DIVERGENTE",
]);

export function estadoIncertoNaSefaz(chaveAcesso: string | null, erros: string | null): boolean {
  return Boolean(chaveAcesso) && codigosErro(erros).some((c) => CODIGOS_ESTADO_INCERTO.has(c));
}
