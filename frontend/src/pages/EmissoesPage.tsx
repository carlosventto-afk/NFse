import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, FilePlus2, RefreshCw, Send, Trash2, Upload } from "lucide-react";
import {
  cancelarEmissao, emitirEmissao, emitirEmissoesLote, excluirEmissao, excluirEmissoesLote, listarEmissoes,
  urlDownloadPdfsLote, urlDownloadXmlsLote, urlPdf, urlRequisicaoBruta, urlRespostaBruta, urlXml,
} from "../api/emissoes";
import type { TipoFiltroData } from "../api/emissoes";
import { obterToken } from "../api/client";
import type { Emissao } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import MenuAcoes from "../components/MenuAcoes";
import Modal from "../components/Modal";
import { CLASSES_PILULA, ROTULOS_STATUS } from "../lib/status";
import { formatarData, formatarMoeda, plural } from "../lib/formato";
import { useAuth } from "../context/AuthContext";
import { textoErros } from "../lib/erros";

// Abas de filtro acima da grade (os "filtros salvos" do Acumatica). Cada
// aba agrupa os status que pedem a mesma reacao de quem opera.
const ABAS: Array<{ chave: string; rotulo: string; status: string[] | null }> = [
  { chave: "", rotulo: "Todas", status: null },
  { chave: "aguardando_emissao", rotulo: "Aguardando emissão", status: ["aguardando_emissao"] },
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

function competenciaCurta(iso: string): string {
  const [ano, mes] = iso.split("-");
  return `${mes}/${ano}`;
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

export default function EmissoesPage({ abasDocumento }: { abasDocumento?: ReactNode } = {}) {
  const { payload } = useAuth();
  const [parametros, setParametros] = useSearchParams();
  const abaAtiva = ABAS.find((a) => a.chave === (parametros.get("status") ?? "")) ?? ABAS[0];

  const [emissoes, setEmissoes] = useState<Emissao[]>([]);
  const [filtroTipoData, setFiltroTipoData] = useState<TipoFiltroData>("competencia");
  const [filtroInicio, setFiltroInicio] = useState("");
  const [filtroFim, setFiltroFim] = useState("");
  const [selecionados, setSelecionados] = useState<Set<string>>(new Set());
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [cancelandoId, setCancelandoId] = useState<string | null>(null);
  const [motivo, setMotivo] = useState("");
  const [codigoMotivo, setCodigoMotivo] = useState("9");

  // Busca tudo do periodo e filtra por aba no cliente: assim cada aba
  // mostra quantas notas tem sem precisar de uma requisicao por status.
  async function carregar() {
    setCarregando(true);
    setErro(null);
    setSelecionados(new Set());
    try {
      setEmissoes(await listarEmissoes(undefined, filtroTipoData, filtroInicio || undefined, filtroFim || undefined));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as emissões");
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    // input[type=date] dispara onChange a cada digito do dia/mes/ano
    // preenchido -- sem debounce, cada digito recarregava e re-renderizava
    // a tabela inteira (quase 3 mil linhas), travando a digitacao.
    const temporizador = setTimeout(() => {
      carregar();
    }, 400);
    return () => clearTimeout(temporizador);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtroTipoData, filtroInicio, filtroFim]);

  const contagemPorAba = useMemo(() => {
    const contagem: Record<string, number> = {};
    for (const aba of ABAS) {
      contagem[aba.chave] = aba.status ? emissoes.filter((e) => aba.status!.includes(e.status)).length : emissoes.length;
    }
    return contagem;
  }, [emissoes]);

  const visiveis = useMemo(
    () => (abaAtiva.status ? emissoes.filter((e) => abaAtiva.status!.includes(e.status)) : emissoes),
    [emissoes, abaAtiva],
  );

  function trocarAba(chave: string) {
    setSelecionados(new Set());
    // Preserva os outros parametros (ex.: `documento` da Gestao de notas).
    setParametros((atuais) => {
      const novos = new URLSearchParams(atuais);
      if (chave) novos.set("status", chave); else novos.delete("status");
      return novos;
    }, { replace: true });
  }

  const todosSelecionados = visiveis.length > 0 && visiveis.every((e) => selecionados.has(e.id));
  const valorVisivel = visiveis.reduce((soma, e) => soma + Number(e.valor), 0);
  const valorSelecionado = visiveis.filter((e) => selecionados.has(e.id)).reduce((s, e) => s + Number(e.valor), 0);

  function alternarSelecao(id: string) {
    setSelecionados((atual) => {
      const novo = new Set(atual);
      if (novo.has(id)) {
        novo.delete(id);
      } else {
        novo.add(id);
      }
      return novo;
    });
  }

  function alternarSelecaoTodos() {
    setSelecionados(todosSelecionados ? new Set() : new Set(visiveis.map((e) => e.id)));
  }

  async function confirmarCancelamento(id: string) {
    setErro(null);
    try {
      await cancelarEmissao(id, motivo, codigoMotivo);
      setCancelandoId(null);
      setMotivo("");
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível cancelar a emissão");
    }
  }

  async function excluir(id: string) {
    if (!window.confirm("Excluir esta emissão? Essa ação não pode ser desfeita.")) return;
    setErro(null);
    try {
      await excluirEmissao(id);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir a emissão");
    }
  }

  async function emitir(id: string) {
    setErro(null);
    try {
      await emitirEmissao(id);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível emitir a nota");
    }
  }

  async function emitirSelecionados() {
    setErro(null);
    setAviso(null);
    try {
      const resultado = await emitirEmissoesLote(Array.from(selecionados));
      setAviso(
        resultado.puladas > 0
          ? `${plural(resultado.emitidas, "nota enviada", "notas enviadas")} para emissão. `
            + `${plural(resultado.puladas, "nota não pôde", "notas não puderam")} ser emitida(s): `
            + "só é possível emitir o que está aguardando emissão ou rejeitado."
          : `${plural(resultado.emitidas, "nota enviada", "notas enviadas")} para emissão.`,
      );
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível emitir as notas selecionadas");
    }
  }

  async function excluirSelecionados() {
    if (!window.confirm(`Excluir ${selecionados.size} emissões selecionadas? Essa ação não pode ser desfeita.`)) return;
    setErro(null);
    setAviso(null);
    try {
      const resultado = await excluirEmissoesLote(Array.from(selecionados));
      setAviso(
        resultado.puladas > 0
          ? `${plural(resultado.excluidas, "nota excluída", "notas excluídas")}. `
            + `${plural(resultado.puladas, "nota não pôde", "notas não puderam")} ser excluída(s): `
            + "nota autorizada em produção ou status que não permite exclusão."
          : `${plural(resultado.excluidas, "nota excluída", "notas excluídas")}.`,
      );
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir as notas selecionadas");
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

  async function baixarSelecionados(url: string, nomeArquivo: string) {
    const token = obterToken();
    const resposta = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ ids: Array.from(selecionados) }),
    });
    if (!resposta.ok) {
      setErro(await extrairDetalheErro(resposta, "Não foi possível baixar os arquivos selecionados"));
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
            <Link to="/importar-csv" className="acao-texto botao-link"><Upload size={16} aria-hidden="true" />Importar vendas</Link>
            <Link to="/emissao-avulsa" className="acao-texto botao-link"><FilePlus2 size={16} aria-hidden="true" />Emitir nota avulsa</Link>
            <button className="acao-texto" onClick={carregar} disabled={carregando}>
              <RefreshCw size={16} aria-hidden="true" />
              {carregando ? "Atualizando" : "Atualizar"}
            </button>
          </>
        }
      />
      {abasDocumento}

      {erro && (
        <div className="faixa faixa-erro" role="alert">
          <div><strong>Algo não deu certo</strong><p>{erro}</p></div>
        </div>
      )}
      {aviso && (
        <div className="faixa faixa-ok" role="status">
          <div><p style={{ color: "var(--grafite)", margin: 0 }}>{aviso}</p></div>
          <button className="acao-texto faixa-acao" onClick={() => setAviso(null)}>Fechar</button>
        </div>
      )}

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar por situação">
          {ABAS.map((aba) => {
            const qtd = contagemPorAba[aba.chave] ?? 0;
            return (
              <button
                key={aba.chave}
                role="tab"
                className="aba"
                aria-selected={aba.chave === abaAtiva.chave}
                onClick={() => trocarAba(aba.chave)}
              >
                {aba.rotulo}
                <span className={`aba-contagem${aba.chave === "rejeitada" && qtd > 0 ? " alerta" : ""}`}>{qtd}</span>
              </button>
            );
          })}
        </div>

        <div className="barra-grade">
          {selecionados.size > 0 ? (
            <>
              <span className="contagem-selecao">{plural(selecionados.size, "selecionada", "selecionadas")}</span>
              <button className="acao-texto" onClick={emitirSelecionados}><Send size={16} aria-hidden="true" />Emitir</button>
              <button className="acao-texto" onClick={() => baixarSelecionados(urlDownloadPdfsLote(), "notas_pdf.zip")}>
                <Download size={16} aria-hidden="true" />PDFs
              </button>
              <button className="acao-texto" onClick={() => baixarSelecionados(urlDownloadXmlsLote(), "notas_xml.zip")}>
                <Download size={16} aria-hidden="true" />XMLs
              </button>
              <button className="acao-texto perigo" onClick={excluirSelecionados}><Trash2 size={16} aria-hidden="true" />Excluir</button>
            </>
          ) : (
            <span className="ajuda">Selecione notas para emitir, baixar ou excluir em lote.</span>
          )}
          <div className="barra-grade-filtros">
            <label htmlFor="tipo_data" className="sr-only">Filtrar datas por</label>
            <select id="tipo_data" value={filtroTipoData} onChange={(e) => setFiltroTipoData(e.target.value as TipoFiltroData)}>
              <option value="competencia">Competência</option>
              <option value="data_venda">Data da venda</option>
            </select>
            <label htmlFor="data_inicio">de</label>
            <input id="data_inicio" type="date" value={filtroInicio} onChange={(e) => setFiltroInicio(e.target.value)} />
            <label htmlFor="data_fim">até</label>
            <input id="data_fim" type="date" value={filtroFim} onChange={(e) => setFiltroFim(e.target.value)} />
          </div>
        </div>

        {carregando && emissoes.length === 0 ? (
          <div className="grade-vazia">Carregando notas…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>Nenhuma nota {abaAtiva.chave ? `em “${abaAtiva.rotulo}”` : "neste período"}.</strong>
            {abaAtiva.chave ? (
              <button className="link-acao" onClick={() => trocarAba("")}>Ver todas as notas</button>
            ) : (
              <Link to="/importar-csv">Importar as vendas do mês</Link>
            )}
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th className="col-check">
                    <input type="checkbox" checked={todosSelecionados} onChange={alternarSelecaoTodos} aria-label="Selecionar todas" />
                  </th>
                  <th>Número</th>
                  <th>Situação</th>
                  <th className="col-valor">Valor</th>
                  <th>Venda</th>
                  <th>Competência</th>
                  <th>Pagamento</th>
                  <th>Bandeira</th>
                  <th>Origem</th>
                  <th>Motivo da rejeição</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((emissao) => (
                  <tr key={emissao.id} className={selecionados.has(emissao.id) ? "selecionada" : undefined}>
                    <td className="col-check">
                      <input
                        type="checkbox"
                        checked={selecionados.has(emissao.id)}
                        onChange={() => alternarSelecao(emissao.id)}
                        aria-label={`Selecionar nota ${emissao.numero ?? "sem número"}`}
                      />
                    </td>
                    <td className="num">
                      {emissao.numero ? `${emissao.serie}/${emissao.numero}` : <span className="sem-erro">—</span>}
                      {emissao.ambiente === "homologacao" && <span className="etiqueta-homologacao">Homologação</span>}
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
                    <td className="col-valor num">{formatarMoeda(emissao.valor)}</td>
                    <td className="num">{formatarData(emissao.data_vencimento)}</td>
                    <td className="num col-secundaria">{competenciaCurta(emissao.competencia)}</td>
                    <td>{emissao.produto ?? "—"}</td>
                    <td className="col-secundaria">{emissao.bandeira ?? "—"}</td>
                    <td className="col-secundaria">{emissao.origem === "csv" ? "Planilha" : emissao.origem === "manual" ? "Avulsa" : emissao.origem}</td>
                    <td>
                      {emissao.erros ? (
                        <span className="erro-texto" title={textoErros(emissao.erros)}>{textoErros(emissao.erros)}</span>
                      ) : (
                        <span className="sem-erro">—</span>
                      )}
                    </td>
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        {emissao.status === "aguardando_emissao" && (
                          <>
                            <button onClick={() => emitir(emissao.id)}>Emitir</button>
                            <button className="perigo" onClick={() => excluir(emissao.id)} aria-label="Excluir"><Trash2 size={15} /></button>
                          </>
                        )}
                        {emissao.status === "pendente" && (
                          <button className="perigo" onClick={() => excluir(emissao.id)} aria-label="Excluir"><Trash2 size={15} /></button>
                        )}
                        {emissao.status === "autorizada" && (
                          <>
                            <button className="secundario" onClick={() => baixar(urlPdf(emissao.id), `NFSe_${emissao.serie}_${emissao.numero}.pdf`)}>PDF</button>
                            <MenuAcoes
                              itens={[
                                { rotulo: "Baixar XML", onClick: () => baixar(urlXml(emissao.id), `NFSe_${emissao.serie}_${emissao.numero}.xml`) },
                                { rotulo: "Resposta da prefeitura", onClick: () => baixar(urlRespostaBruta(emissao.id), `RESPOSTA_${emissao.serie}_${emissao.numero}.json`) },
                                { rotulo: "Cancelar nota", perigo: true, onClick: () => setCancelandoId(emissao.id) },
                                // Autorizada em producao so pode ser excluida pelo admin da
                                // plataforma (ver _pode_excluir no backend) -- esconde o item
                                // em vez de deixar clicar e tomar 409, pra quem nao e. Notas
                                // antigas sem emissao.ambiente registrado (null) caem aqui como
                                // "nao producao" -- se a empresa estiver em producao hoje, o
                                // backend ainda pode recusar; e so uma aproximacao de UX, quem
                                // decide de verdade e sempre o backend.
                                ...(emissao.ambiente !== "producao" || payload?.eh_admin_plataforma
                                  ? [{ rotulo: "Excluir", perigo: true, onClick: () => excluir(emissao.id) }]
                                  : []),
                              ]}
                            />
                          </>
                        )}
                        {emissao.status === "rejeitada" && (
                          <>
                            <button onClick={() => emitir(emissao.id)}>Reemitir</button>
                            <MenuAcoes
                              itens={[
                                { rotulo: "Baixar XML", onClick: () => baixar(urlXml(emissao.id), `DPS_${emissao.serie}_${emissao.numero}.xml`) },
                                { rotulo: "Resposta da prefeitura", onClick: () => baixar(urlRespostaBruta(emissao.id), `RESPOSTA_${emissao.serie}_${emissao.numero}.json`) },
                                { rotulo: "Requisição enviada", onClick: () => baixar(urlRequisicaoBruta(emissao.id), `REQUISICAO_${emissao.serie}_${emissao.numero}.json`) },
                                { rotulo: "Excluir", perigo: true, onClick: () => excluir(emissao.id) },
                              ]}
                            />
                          </>
                        )}
                        {(emissao.status === "cancelamento_aguardando_confirmacao" || emissao.status === "erro_cancelamento") && (
                          <button
                            className="secundario"
                            onClick={() => baixar(urlRespostaBruta(emissao.id), `RESPOSTA_${emissao.serie}_${emissao.numero}.json`)}
                          >
                            Resposta da prefeitura
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="rodape-grade">
          <span><strong>{plural(visiveis.length, "nota", "notas")}</strong></span>
          <span>Total <strong>{formatarMoeda(valorVisivel)}</strong></span>
          {selecionados.size > 0 && (
            <span>Selecionadas <strong>{formatarMoeda(valorSelecionado)}</strong></span>
          )}
        </div>
      </div>

      {cancelandoId && (
        <Modal titulo="Cancelar nota" aoFechar={() => setCancelandoId(null)}>
          <p className="ajuda" style={{ marginTop: 0 }}>
            O cancelamento é enviado à prefeitura. A nota só muda para cancelada quando ela confirmar.
          </p>
          <div className="form-linha">
            <label htmlFor="codigo_motivo">Motivo</label>
            <select id="codigo_motivo" value={codigoMotivo} onChange={(e) => setCodigoMotivo(e.target.value)}>
              <option value="1">Erro na emissão</option>
              <option value="2">Serviço não prestado</option>
              <option value="9">Outros</option>
            </select>
          </div>
          <div className="form-linha">
            <label htmlFor="motivo">Detalhe</label>
            <input id="motivo" required value={motivo} onChange={(e) => setMotivo(e.target.value)} />
          </div>
          <div className="botoes">
            <button onClick={() => confirmarCancelamento(cancelandoId)} disabled={!motivo.trim()}>Cancelar nota</button>
            <button className="secundario" onClick={() => setCancelandoId(null)}>Voltar</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
