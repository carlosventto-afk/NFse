export const CHAVE_TOKEN = "nfse.token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function obterToken(): string | null {
  return localStorage.getItem(CHAVE_TOKEN);
}

export function salvarToken(token: string): void {
  localStorage.setItem(CHAVE_TOKEN, token);
}

export function limparToken(): void {
  localStorage.removeItem(CHAVE_TOKEN);
}

const NOMES_CAMPOS: Record<string, string> = {
  codigo_interno: "Código",
  descricao: "Descrição",
  ncm: "NCM",
  cfop_padrao: "CFOP",
  unidade: "Unidade",
  cst_icms: "CST do ICMS",
  csosn_icms: "CSOSN",
  codigo_anp: "Código na ANP",
  descricao_anp: "Descrição na ANP",
  percentual_biodiesel: "% de biodiesel",
  aliquota_ad_rem_icms: "Alíquota ad rem do ICMS",
  gtin: "GTIN",
  cest: "CEST",
  cst_pis: "CST do PIS",
  cst_cofins: "CST do COFINS",
  unidade_tributavel: "Unidade tributável",
  fator_unidade_tributavel: "Fator da unidade tributável",
};

/** `detail` do FastAPI vira texto legivel: string como veio; lista de strings
 * (erros de negocio) ou de objetos do pydantic (`{loc, msg, ...}`) viram as
 * mensagens separadas por "; ". Formato desconhecido cai no JSON do corpo. */
export function mensagemDoDetalhe(corpo: unknown): string {
  const detalhe = (corpo as { detail?: unknown } | null)?.detail;
  if (typeof detalhe === "string") return detalhe;
  if (Array.isArray(detalhe)) {
    const mensagens = detalhe
      .map((item) => {
        if (typeof item === "string") return item;
        const { msg, loc } = (item ?? {}) as { msg?: unknown; loc?: unknown };
        if (typeof msg !== "string") return null;
        const texto = msg.replace(/^Value error, /, "");
        // loc = ["body", "campo"]: o nome do campo diz ao usuario onde corrigir.
        const campo = Array.isArray(loc) ? loc.filter((p) => p !== "body").join(".") : "";
        return campo ? `${NOMES_CAMPOS[campo] ?? campo}: ${texto}` : texto;
      })
      .filter((m): m is string => !!m);
    if (mensagens.length > 0) return mensagens.join("; ");
  }
  return JSON.stringify(corpo);
}

async function tratarResposta<T>(resposta: Response): Promise<T> {
  if (resposta.status === 401) {
    limparToken();
    window.location.href = "/login";
    throw new ApiError(401, "Sessao expirada");
  }
  if (!resposta.ok) {
    let detalhe = resposta.statusText;
    try {
      detalhe = mensagemDoDetalhe(await resposta.json());
    } catch {
      // corpo nao era JSON, mantem o statusText
    }
    throw new ApiError(resposta.status, detalhe);
  }
  if (resposta.status === 204) {
    return undefined as T;
  }
  return (await resposta.json()) as T;
}

export async function apiFetch<T>(caminho: string, opcoes: RequestInit = {}): Promise<T> {
  const token = obterToken();
  const cabecalhos = new Headers(opcoes.headers);
  if (token) {
    cabecalhos.set("Authorization", `Bearer ${token}`);
  }
  const resposta = await fetch(caminho, { ...opcoes, headers: cabecalhos });
  return tratarResposta<T>(resposta);
}

export async function apiFetchJson<T>(
  caminho: string, metodo: string, corpo: unknown
): Promise<T> {
  return apiFetch<T>(caminho, {
    method: metodo,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  });
}
