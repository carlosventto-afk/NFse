import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { cancelarEmissaoNfe, listarEmissoesNfe, urlPdfNfe, urlXmlNfe } from "../api/emissoesNfe";
import { obterToken } from "../api/client";
import type { EmissaoNfe } from "../api/types";
import { CLASSES_PILULA, ROTULOS_STATUS } from "../lib/status";

function PilulaStatus({ status }: { status: string }) {
  const classe = CLASSES_PILULA[status] ?? "cancelada";
  return <span className={`pilula ${classe}`}>{ROTULOS_STATUS[status] ?? status}</span>;
}

function salvarBlobComoArquivo(blob: Blob, nomeArquivo: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = nomeArquivo;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function extrairDetalheErro(resposta: Response, generico: string): Promise<string> {
  try {
    const corpo = await resposta.json();
    return corpo.detail ?? generico;
  } catch {
    return generico;
  }
}

export default function NotasNfePage() {
  const [emissoes, setEmissoes] = useState<EmissaoNfe[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);
  const [cancelandoId, setCancelandoId] = useState<string | null>(null);
  const [justificativa, setJustificativa] = useState("");

  async function carregar() {
    setCarregando(true);
    setErro(null);
    try {
      setEmissoes(await listarEmissoesNfe());
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as notas");
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    carregar();
  }, []);

  async function confirmarCancelamento(id: string) {
    setErro(null);
    try {
      await cancelarEmissaoNfe(id, justificativa);
      setCancelandoId(null);
      setJustificativa("");
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível cancelar a nota");
    }
  }

  async function baixar(url: string, nomeArquivo: string) {
    const token = obterToken();
    const resposta = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!resposta.ok) {
      setErro(await extrairDetalheErro(resposta, "Não foi possível baixar o arquivo"));
      return;
    }
    salvarBlobComoArquivo(await resposta.blob(), nomeArquivo);
  }

  const totalNotas = emissoes.length;
  const valorTotal = emissoes.reduce(
    (soma, e) => soma + e.itens.reduce((s, i) => s + Number(i.valor_total), 0), 0,
  );

  return (
    <div>
      <h1>Notas NF-e</h1>
      <div className="totalizador">
        <span><strong>{totalNotas}</strong> nota{totalNotas === 1 ? "" : "s"}</span>
        <span>Total: <strong>R$ {valorTotal.toFixed(2)}</strong></span>
        <button className="secundario" onClick={carregar} disabled={carregando}>
          {carregando ? "Atualizando..." : "Atualizar"}
        </button>
        <Link to="/emitir-nfe"><button type="button">Emitir NF-e</button></Link>
      </div>

      {erro && <p className="erro">{erro}</p>}

      {carregando ? (
        <p>Carregando...</p>
      ) : emissoes.length === 0 ? (
        <p className="ajuda">
          Nenhuma NF-e emitida ainda. Comece em <Link to="/emitir-nfe">Emitir NF-e</Link>.
        </p>
      ) : (
        <div className="painel-tabela">
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Número</th><th>Status</th><th>Itens</th><th className="col-valor">Valor</th>
                  <th>Chave de acesso</th><th>Erro</th><th></th>
                </tr>
              </thead>
              <tbody>
                {emissoes.map((emissao) => {
                  const valor = emissao.itens.reduce((s, i) => s + Number(i.valor_total), 0);
                  return (
                    <tr key={emissao.id}>
                      <td className="num">{emissao.serie}/{emissao.numero}</td>
                      <td>
                        <PilulaStatus status={emissao.status} />
                        {emissao.proxima_tentativa_em && (
                          <div className="ajuda" title={`Tentativa automática ${emissao.tentativas_reemissao}/3`}>
                            Nova tentativa às{" "}
                            {new Date(emissao.proxima_tentativa_em).toLocaleTimeString("pt-BR", {
                              hour: "2-digit", minute: "2-digit",
                            })}
                          </div>
                        )}
                      </td>
                      <td>{emissao.itens.length}</td>
                      <td className="col-valor num">R$ {valor.toFixed(2)}</td>
                      <td className="num">{emissao.chave_acesso ?? "—"}</td>
                      <td>
                        {emissao.erros ? (
                          <span className="erro-texto" title={emissao.erros}>{emissao.erros}</span>
                        ) : (
                          <span className="sem-erro">—</span>
                        )}
                      </td>
                      <td className="celula-acoes">
                        {emissao.status === "autorizada" && (
                          <>
                            <button
                              className="secundario"
                              onClick={() => baixar(urlPdfNfe(emissao.id), `NFe_${emissao.serie}_${emissao.numero}.pdf`)}
                            >
                              PDF
                            </button>
                            <button
                              className="secundario"
                              onClick={() => baixar(urlXmlNfe(emissao.id), `NFe_${emissao.serie}_${emissao.numero}.xml`)}
                            >
                              XML
                            </button>
                            <button className="perigo" onClick={() => setCancelandoId(emissao.id)}>Cancelar</button>
                          </>
                        )}
                        {emissao.status === "rejeitada" && (
                          <button
                            className="secundario"
                            onClick={() => baixar(urlXmlNfe(emissao.id), `NFe_${emissao.serie}_${emissao.numero}.xml`)}
                          >
                            XML
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {cancelandoId && (
        <div className="cartao">
          <h2>Cancelar NF-e</h2>
          <p className="ajuda">
            Registra o pedido de cancelamento (15 a 255 caracteres). O envio do evento à SEFAZ ainda
            depende de aprovação dentro do prazo legal.
          </p>
          <div className="form-linha">
            <label htmlFor="justificativa">Justificativa</label>
            <textarea
              id="justificativa" required minLength={15} maxLength={255} value={justificativa}
              onChange={(e) => setJustificativa(e.target.value)}
            />
          </div>
          <button onClick={() => confirmarCancelamento(cancelandoId)}>Confirmar cancelamento</button>
          <button className="secundario" onClick={() => { setCancelandoId(null); setJustificativa(""); }}>Voltar</button>
        </div>
      )}
    </div>
  );
}
