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
