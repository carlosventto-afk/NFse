import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { PackagePlus, Receipt, RefreshCw } from "lucide-react";
import { cancelarEmissaoNfe, listarEmissoesNfe, reenviarEmissaoNfe, urlPdfNfe, urlXmlCancelamentoNfe, urlXmlNfe } from "../api/emissoesNfe";
import { estadoIncertoNaSefaz, textoErros } from "../lib/erros";
import { listarClientes } from "../api/clientes";
import { excluirRascunhoNfe, listarRascunhosNfe } from "../api/rascunhosNfe";
import { useAuth } from "../context/AuthContext";
import { apagarLocal, chaveRascunho } from "../lib/rascunhoLocal";
import { obterToken } from "../api/client";
import type { Cliente, EmissaoNfe, RascunhoNfeResumo } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import MenuAcoes from "../components/MenuAcoes";
import Modal from "../components/Modal";
import { CLASSES_PILULA, ROTULOS_STATUS } from "../lib/status";
import { formatarMoeda, plural } from "../lib/formato";

// Aba fora do filtro por situacao: rascunhos ainda nao sao notas.
const ABA_RASCUNHOS = "rascunhos";

const ABAS: Array<{ chave: string; rotulo: string; status: string[] | null }> = [
  { chave: "", rotulo: "Todas", status: null },
  {
    chave: "pendente", rotulo: "Em processamento",
    status: ["pendente", "cancelamento_pendente", "aguardando_confirmacao", "cancelamento_aguardando_confirmacao"],
  },
  { chave: "rejeitada", rotulo: "Rejeitadas", status: ["rejeitada", "erro_cancelamento"] },
  { chave: "autorizada", rotulo: "Autorizadas", status: ["autorizada"] },
  { chave: "cancelada", rotulo: "Canceladas", status: ["cancelada"] },
];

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

function valorDaNota(emissao: EmissaoNfe): number {
  return emissao.itens.reduce((s, i) => s + Number(i.valor_total), 0);
}

function dataHora(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function prefixoArquivo(emissao: EmissaoNfe): string {
  return emissao.modelo === 65 ? "NFCe" : "NFe";
}

export default function NotasNfePage({ modelo, abasDocumento }: { modelo: 55 | 65; abasDocumento?: ReactNode }) {
  const nomeDocumento = modelo === 65 ? "NFC-e" : "NF-e";
  const [emissoes, setEmissoes] = useState<EmissaoNfe[]>([]);
  const [clientes, setClientes] = useState<Map<string, Cliente>>(new Map());
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);
  const [aba, setAba] = useState("");
  const [cancelandoId, setCancelandoId] = useState<string | null>(null);
  const notaCancelando = emissoes.find((e) => e.id === cancelandoId) ?? null;
  const [justificativa, setJustificativa] = useState("");
  const { payload } = useAuth();
  const [rascunhos, setRascunhos] = useState<RascunhoNfeResumo[]>([]);
  const [excluindoRascunho, setExcluindoRascunho] = useState<RascunhoNfeResumo | null>(null);

  async function carregar() {
    setCarregando(true);
    setErro(null);
    try {
      const [notas, listaClientes, listaRascunhos] = await Promise.all([
        listarEmissoesNfe(), listarClientes(),
        // Falha nos rascunhos nao pode esconder as notas.
        listarRascunhosNfe(modelo).catch(() => [] as RascunhoNfeResumo[]),
      ]);
      setEmissoes(notas.filter((n) => n.modelo === modelo));
      setRascunhos(listaRascunhos);
      setClientes(new Map(listaClientes.map((c) => [c.id, c])));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as notas");
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    carregar();
  }, []);

  const abaAtiva = ABAS.find((a) => a.chave === aba) ?? ABAS[0];
  const contagem = useMemo(() => Object.fromEntries(
    ABAS.map((a) => [a.chave, a.status ? emissoes.filter((e) => a.status!.includes(e.status)).length : emissoes.length]),
  ), [emissoes]);
  const visiveis = abaAtiva.status ? emissoes.filter((e) => abaAtiva.status!.includes(e.status)) : emissoes;
  const valorVisivel = visiveis.reduce((soma, e) => soma + valorDaNota(e), 0);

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

  async function reenviar(id: string) {
    setErro(null);
    try {
      await reenviarEmissaoNfe(id);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível reenviar a nota");
    }
  }

  async function confirmarExclusaoRascunho(alvo: RascunhoNfeResumo) {
    setErro(null);
    try {
      await excluirRascunhoNfe(alvo.id);
      if (payload?.empresa_id && payload.sub) {
        apagarLocal(chaveRascunho(payload.empresa_id, payload.sub, alvo.modelo, alvo.id));
      }
      setExcluindoRascunho(null);
      setRascunhos((atual) => atual.filter((r) => r.id !== alvo.id));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir o rascunho");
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

  return (
    <div>
      <CabecalhoPagina
        titulo="Gestão de notas"
        acoes={
          <>
            {modelo === 65
              ? <Link to="/emitir-nfce" className="acao-texto botao-link"><Receipt size={16} aria-hidden="true" />Emitir NFC-e</Link>
              : <Link to="/emitir-nfe" className="acao-texto botao-link"><PackagePlus size={16} aria-hidden="true" />Emitir NF-e</Link>}
            <button className="acao-texto" onClick={carregar} disabled={carregando}>
              <RefreshCw size={16} aria-hidden="true" />{carregando ? "Atualizando" : "Atualizar"}
            </button>
          </>
        }
      />
      {abasDocumento}

      {erro && (
        <div className="faixa faixa-erro" role="alert"><div><strong>Algo não deu certo</strong><p>{erro}</p></div></div>
      )}

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar por situação">
          {ABAS.map((a) => (
            <button key={a.chave} role="tab" className="aba" aria-selected={aba !== ABA_RASCUNHOS && a.chave === abaAtiva.chave} onClick={() => setAba(a.chave)}>
              {a.rotulo}
              <span className={`aba-contagem${a.chave === "rejeitada" && contagem[a.chave] > 0 ? " alerta" : ""}`}>{contagem[a.chave]}</span>
            </button>
          ))}
          <button
            role="tab" className="aba" aria-selected={aba === ABA_RASCUNHOS} onClick={() => setAba(ABA_RASCUNHOS)}
          >
            Rascunhos<span className="aba-contagem">{rascunhos.length}</span>
          </button>
        </div>

        {aba === ABA_RASCUNHOS ? (
          rascunhos.length === 0 ? (
            <div className="grade-vazia">
              <strong>Nenhum rascunho salvo.</strong>
              <span>Use “Salvar rascunho” na tela de emissão para continuar uma nota depois.</span>
            </div>
          ) : (
            <div className="rolagem-tabela">
              <table>
                <thead>
                  <tr>
                    <th>Resumo</th><th>Salvo por</th><th>Quando</th>
                    <th className="col-acoes"><span className="sr-only">Ações</span></th>
                  </tr>
                </thead>
                <tbody>
                  {rascunhos.map((r) => (
                    <tr key={r.id}>
                      <td>{r.resumo}</td>
                      <td className="col-secundaria">{r.atualizado_por_email}</td>
                      <td className="num col-secundaria">{dataHora(r.atualizado_em)}</td>
                      <td className="col-acoes">
                        <div className="celula-acoes">
                          <Link
                            className="acao-texto botao-link"
                            to={`${r.modelo === 65 ? "/emitir-nfce" : "/emitir-nfe"}?rascunho=${r.id}`}
                          >
                            Continuar
                          </Link>
                          <button className="secundario" onClick={() => setExcluindoRascunho(r)}>Excluir</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : carregando && emissoes.length === 0 ? (
          <div className="grade-vazia">Carregando notas…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>{emissoes.length === 0 ? `Nenhuma ${nomeDocumento} emitida ainda.` : `Nenhuma nota em “${abaAtiva.rotulo}”.`}</strong>
            <Link to={modelo === 65 ? "/emitir-nfce" : "/emitir-nfe"}>Emitir uma {nomeDocumento}</Link>
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Número</th><th>Situação</th><th>Destinatário</th><th>Criada em</th>
                  <th className="col-valor">Itens</th><th className="col-valor">Valor</th>
                  <th>Chave de acesso</th><th>Motivo da rejeição</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((emissao) => (
                  <tr key={emissao.id}>
                    <td className="num">
                      {emissao.serie}/{emissao.numero}
                    </td>
                    <td>
                      <PilulaStatus status={emissao.status} />
                      {emissao.proxima_tentativa_em && (
                        <div className="ajuda" title={`Tentativa automática ${emissao.tentativas_reemissao}/3`}>
                          Nova tentativa às{" "}
                          {new Date(emissao.proxima_tentativa_em).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}
                        </div>
                      )}
                    </td>
                    <td>
                      {emissao.cliente_id
                        ? clientes.get(emissao.cliente_id)?.nome ?? "—"
                        : <span className="ajuda">Consumidor não identificado</span>}
                    </td>
                    <td className="num col-secundaria">{dataHora(emissao.criado_em)}</td>
                    <td className="col-valor num">{emissao.itens.length}</td>
                    <td className="col-valor num">{formatarMoeda(valorDaNota(emissao))}</td>
                    <td className="num col-secundaria" title={emissao.chave_acesso ?? undefined}>
                      {emissao.chave_acesso ? `${emissao.chave_acesso.slice(0, 4)}…${emissao.chave_acesso.slice(-6)}` : "—"}
                    </td>
                    <td>
                      {emissao.erros ? <span className="erro-texto" title={textoErros(emissao.erros)}>{textoErros(emissao.erros)}</span> : <span className="sem-erro">—</span>}
                    </td>
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        {emissao.status === "autorizada" && (
                          <>
                            <button
                              className="secundario"
                              title={emissao.modelo === 65 ? "Cupom de 80 mm para impressora térmica" : undefined}
                              onClick={() => baixar(urlPdfNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}.pdf`)}
                            >
                              {emissao.modelo === 65 ? "Cupom" : "DANFE"}
                            </button>
                            <MenuAcoes
                              itens={[
                                { rotulo: "Baixar XML", onClick: () => baixar(urlXmlNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}.xml`) },
                                { rotulo: "Copiar chave de acesso", onClick: () => navigator.clipboard?.writeText(emissao.chave_acesso ?? "") },
                                { rotulo: "Cancelar nota", perigo: true, onClick: () => setCancelandoId(emissao.id) },
                              ]}
                            />
                          </>
                        )}
                        {emissao.status === "rejeitada" && !emissao.protocolo_autorizacao && (
                          <>
                            {!estadoIncertoNaSefaz(emissao.chave_acesso, emissao.erros) && <Link
                              className="botao-secundario"
                              to={`${emissao.modelo === 65 ? "/emitir-nfce" : "/emitir-nfe"}?nota=${emissao.id}`}
                            >
                              Corrigir
                            </Link>}
                            <MenuAcoes
                              itens={[
                                { rotulo: "Reenviar agora", onClick: () => reenviar(emissao.id) },
                                ...(emissao.chave_acesso ? [{ rotulo: "Baixar XML", onClick: () => baixar(urlXmlNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}.xml`) }] : []),
                              ]}
                            />
                          </>
                        )}
                        {emissao.status === "rejeitada" && emissao.protocolo_autorizacao && (
                          <button className="secundario" onClick={() => baixar(urlXmlNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}.xml`)}>
                            XML
                          </button>
                        )}
                        {emissao.status === "erro_cancelamento" && (
                          <button className="secundario" onClick={() => {
                            setJustificativa(emissao.justificativa_cancelamento ?? "");
                            setCancelandoId(emissao.id);
                          }}>
                            Cancelar de novo
                          </button>
                        )}
                        {emissao.status === "cancelada" && (
                          <MenuAcoes
                            itens={[
                              { rotulo: "Baixar XML da nota", onClick: () => baixar(urlXmlNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}.xml`) },
                              {
                                rotulo: "Baixar comprovante do cancelamento",
                                onClick: () => baixar(urlXmlCancelamentoNfe(emissao.id), `${prefixoArquivo(emissao)}_${emissao.serie}_${emissao.numero}_cancelamento.xml`),
                              },
                            ]}
                          />
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {aba !== ABA_RASCUNHOS && <div className="rodape-grade">
          <span><strong>{plural(visiveis.length, "nota", "notas")}</strong></span>
          <span>Total <strong>{formatarMoeda(valorVisivel)}</strong></span>
        </div>}
      </div>

      {excluindoRascunho && (
        <Modal titulo="Excluir rascunho" aoFechar={() => setExcluindoRascunho(null)}>
          <p style={{ marginTop: 0 }}>
            Excluir o rascunho “{excluindoRascunho.resumo}”? Ele some para todos os usuários da empresa.
          </p>
          <div className="botoes">
            <button onClick={() => confirmarExclusaoRascunho(excluindoRascunho)}>Excluir rascunho</button>
            <button className="secundario" onClick={() => setExcluindoRascunho(null)}>Voltar</button>
          </div>
        </Modal>
      )}

      {cancelandoId && (
        <Modal titulo={`Cancelar ${nomeDocumento}`} aoFechar={() => { setCancelandoId(null); setJustificativa(""); }}>
          <p className="ajuda" style={{ marginTop: 0 }}>
            O pedido vai para a SEFAZ em seguida e a situação muda para “Cancelada” quando ela homologar.
            A SEFAZ aceita o cancelamento em até 24 horas após a autorização
            {notaCancelando?.autorizada_em
              ? ` (esta nota foi autorizada em ${dataHora(notaCancelando.autorizada_em)}).`
              : "."}
          </p>
          <div className="form-linha">
            <label htmlFor="justificativa">Justificativa <span className="exemplo-campo">de 15 a 255 caracteres</span></label>
            <textarea
              id="justificativa" required minLength={15} maxLength={255} value={justificativa}
              onChange={(e) => setJustificativa(e.target.value)}
            />
            <span className="ajuda">{justificativa.trim().length}/255</span>
          </div>
          <div className="botoes">
            <button onClick={() => confirmarCancelamento(cancelandoId)} disabled={justificativa.trim().length < 15}>
              Cancelar nota
            </button>
            <button className="secundario" onClick={() => { setCancelandoId(null); setJustificativa(""); }}>Voltar</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
