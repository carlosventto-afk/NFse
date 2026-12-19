import { useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { obterToken } from "../api/client";
import {
  listarNotasNacionais, obterStatusMonitor, pedirAtualizacaoMonitor, urlXmlNotaNacional,
  type NotaNacional, type StatusMonitor, type TipoMonitor,
} from "../api/monitorNfse";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { formatarData, formatarDocumento, formatarMesAno, formatarMoeda, plural, ultimosMeses } from "../lib/formato";

const INTERVALO_CONSULTA_MS = 4000;
// Depois disso para de perguntar: o servico de coleta deve estar parado.
const MAX_CONSULTAS = 45;

const ROTULOS_SITUACAO = { autorizada: "Autorizada", cancelada: "Cancelada", substituida: "Substituída" };

function dataHora(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function mensagem(e: unknown, generica: string): string {
  return e instanceof Error ? e.message : generica;
}

function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

/** Quem esta do outro lado: o cliente nas emitidas, o prestador nas tomadas. */
function contraparte(nota: NotaNacional, tipo: TipoMonitor) {
  return tipo === "emitidas"
    ? { nome: nota.tomador_nome, doc: nota.tomador_doc }
    : { nome: nota.prestador_nome, doc: nota.prestador_doc };
}

export default function MonitorNfsePage() {
  const [tipo, setTipo] = useState<TipoMonitor>("emitidas");
  const [mes, setMes] = useState(() => ultimosMeses(1)[0]);
  const [situacao, setSituacao] = useState("");
  const [soAlertas, setSoAlertas] = useState(false);
  const [busca, setBusca] = useState("");
  const [notas, setNotas] = useState<NotaNacional[]>([]);
  const [status, setStatus] = useState<StatusMonitor | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  // Muda a cada lote que chega, para recarregar a lista.
  const [versao, setVersao] = useState(0);
  const tentativas = useRef(0);

  useEffect(() => {
    let cancelado = false;
    setCarregando(true);
    listarNotasNacionais(tipo, mes)
      .then((lista) => { if (!cancelado) { setNotas(lista); setErro(null); } })
      .catch((e) => { if (!cancelado) { setNotas([]); setErro(mensagem(e, "Não foi possível carregar as notas")); } })
      .finally(() => { if (!cancelado) setCarregando(false); });
    return () => { cancelado = true; };
  }, [tipo, mes, versao]);

  useEffect(() => {
    let cancelado = false;
    obterStatusMonitor()
      .then((s) => { if (!cancelado) setStatus(s); })
      .catch((e) => { if (!cancelado) setErro(mensagem(e, "Não foi possível consultar o monitor")); });
    return () => { cancelado = true; };
  }, []);

  // Enquanto o worker busca, acompanha; a lista recarrega quando algo muda.
  useEffect(() => {
    if (!status?.consultando) { tentativas.current = 0; return; }
    if (tentativas.current >= MAX_CONSULTAS) {
      setAviso("A consulta está demorando mais que o normal. Ela continua em segundo plano; volte em alguns minutos.");
      return;
    }
    const espera = setTimeout(() => {
      tentativas.current += 1;
      obterStatusMonitor()
        .then((novo) => {
          if (novo.novas !== status.novas || !novo.consultando) setVersao((v) => v + 1);
          setStatus(novo);
        })
        .catch(() => setStatus({ ...status }));
    }, INTERVALO_CONSULTA_MS);
    return () => clearTimeout(espera);
  }, [status]);

  async function atualizar() {
    setErro(null);
    setAviso(null);
    tentativas.current = 0;
    try {
      const novo = await pedirAtualizacaoMonitor();
      setStatus(novo);
      if (!novo.consultando) setAviso("As notas já foram atualizadas há menos de 1 minuto.");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível pedir a atualização"));
    }
  }

  async function baixarXml(nota: NotaNacional) {
    const token = obterToken();
    const resposta = await fetch(urlXmlNotaNacional(nota.id), { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!resposta.ok) { setErro("Não foi possível baixar o XML"); return; }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resposta.blob());
    link.download = `${nota.chave_acesso}.xml`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  function trocarTipo(novo: TipoMonitor) {
    if (novo === tipo) return;
    setTipo(novo);
    setNotas([]);
    setSoAlertas(false);
  }

  const termo = normalizar(busca.trim());
  const digitos = busca.replace(/\D/g, "");
  const comAlerta = notas.filter((n) => n.alertas.length > 0).length;
  const visiveis = notas.filter((n) => {
    if (situacao && n.situacao !== situacao) return false;
    if (soAlertas && n.alertas.length === 0) return false;
    if (!termo) return true;
    const outro = contraparte(n, tipo);
    return normalizar(`${n.numero ?? ""} ${outro.nome ?? ""} ${n.descricao ?? ""}`).includes(termo)
      || (digitos.length >= 3 && `${outro.doc ?? ""} ${n.chave_acesso}`.includes(digitos));
  });
  // Cancelada e substituida nao valem: ficam fora dos totais.
  const validas = visiveis.filter((n) => n.situacao === "autorizada");
  const total = validas.reduce((s, n) => s + Number(n.valor_servico ?? 0), 0);
  const totalRetido = validas.reduce((s, n) => s + (n.iss_retido ? Number(n.valor_iss ?? 0) : 0), 0);

  return (
    <div>
      <CabecalhoPagina
        titulo="Monitor de NFS-e"
        acoes={
          <button className="acao-texto" onClick={atualizar} disabled={!status || (status.consultando && !aviso)}>
            <RefreshCw size={16} aria-hidden="true" />{status?.consultando ? "Consultando o governo…" : "Atualizar agora"}
          </button>
        }
      />
      <p className="ajuda" role="status">
        Notas de serviço do seu CNPJ no ambiente nacional, consultadas a cada hora.{" "}
        {status?.ultima_consulta_em && (
          <>Última consulta: {dataHora(status.ultima_consulta_em)}{status.novas > 0 && ` · ${plural(status.novas, "nova", "novas")}`}</>
        )}
      </p>

      {erro && (
        <div className="faixa faixa-erro" role="alert"><div><strong>Algo não deu certo</strong><p>{erro}</p></div></div>
      )}
      {status?.ultimo_erro && (
        <div className="faixa faixa-atencao" role="alert">
          <div><strong>A última consulta falhou. As notas abaixo podem estar desatualizadas.</strong><p>{status.ultimo_erro}</p></div>
        </div>
      )}
      {!!status?.ilegiveis && (
        <div className="faixa faixa-atencao">
          <div>
            <strong>{plural(status.ilegiveis, "documento não pôde ser lido", "documentos não puderam ser lidos")}</strong>
            <p>O arquivo foi guardado, mas não aparece na lista. Avise o suporte.</p>
          </div>
        </div>
      )}
      {comAlerta > 0 && (
        <div className="faixa faixa-atencao">
          <div>
            <strong>{plural(comAlerta, "nota não bate", "notas não batem")} com o que está no sistema</strong>
            <p>Confira antes de cancelar ou emitir de novo.</p>
          </div>
          <button className="acao-texto faixa-acao" onClick={() => setSoAlertas((v) => !v)}>
            {soAlertas ? "Ver todas" : "Ver só essas"}
          </button>
        </div>
      )}
      {aviso && <div className="faixa faixa-ok" role="status"><div><p style={{ margin: 0 }}>{aviso}</p></div></div>}

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Tipo de nota">
          {(["emitidas", "tomadas"] as const).map((t) => (
            <button key={t} role="tab" className="aba" aria-selected={t === tipo} onClick={() => trocarTipo(t)}>
              {t === "emitidas" ? "Emitidas" : "Tomadas"}
            </button>
          ))}
        </div>
        <div className="barra-grade">
          <div className="barra-grade-filtros">
            <label htmlFor="monitor-mes">Competência</label>
            <select id="monitor-mes" value={mes} onChange={(e) => setMes(e.target.value)}>
              <option value="">Todas</option>
              {ultimosMeses(36).map((m) => <option key={m} value={m}>{formatarMesAno(m)}</option>)}
            </select>
            <label htmlFor="monitor-situacao">Situação</label>
            <select id="monitor-situacao" value={situacao} onChange={(e) => setSituacao(e.target.value)}>
              <option value="">Todas</option>
              {Object.entries(ROTULOS_SITUACAO).map(([v, r]) => <option key={v} value={v}>{r}</option>)}
            </select>
            <label htmlFor="monitor-busca" className="sr-only">Buscar nota</label>
            <input
              id="monitor-busca" type="search" placeholder="Nome, CNPJ, número ou chave"
              value={busca} onChange={(e) => setBusca(e.target.value)}
            />
          </div>
        </div>

        {carregando && notas.length === 0 ? (
          <div className="grade-vazia">Carregando notas…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            {notas.length > 0 ? (
              <strong>Nenhuma nota com esses filtros.</strong>
            ) : !status?.ultima_consulta_em && !status?.ultimo_erro ? (
              <><strong>Buscando suas notas no governo pela primeira vez.</strong>
                <span>Elas aparecem aqui conforme chegam.</span></>
            ) : (
              <><strong>Nenhuma nota {tipo === "emitidas" ? "emitida" : "tomada"} {mes ? `em ${formatarMesAno(mes)}` : "encontrada"}.</strong>
                {mes && <button className="link-acao" onClick={() => setMes("")}>Ver todas as competências</button>}</>
            )}
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Número</th><th>Situação</th><th>Emissão</th>
                  <th>{tipo === "emitidas" ? "Tomador" : "Prestador"}</th>
                  <th>Competência</th>
                  <th className="col-valor">Valor</th><th className="col-valor">ISS retido</th>
                  {tipo === "emitidas" && <th>Origem</th>}
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((nota) => {
                  const outro = contraparte(nota, tipo);
                  return (
                    <tr key={nota.id}>
                      <td className="num" title={nota.chave_acesso}>{nota.numero || "—"}</td>
                      <td>
                        <span className={`pilula ${nota.situacao === "autorizada" ? "autorizada" : "cancelada"}`}>
                          {ROTULOS_SITUACAO[nota.situacao]}
                        </span>
                      </td>
                      <td className="num">{nota.emitida_em ? new Date(nota.emitida_em).toLocaleDateString("pt-BR") : "—"}</td>
                      <td title={nota.descricao ?? undefined}>
                        {outro.nome || "Não identificado"}
                        <div className="ajuda">
                          {formatarDocumento(outro.doc)}{nota.papel === "intermediario" && " · sua empresa é intermediária"}
                        </div>
                      </td>
                      <td className="num col-secundaria">{formatarData(nota.competencia)}</td>
                      <td className="col-valor num">{formatarMoeda(nota.valor_servico)}</td>
                      <td className="col-valor num">
                        {nota.iss_retido ? (nota.valor_iss ? formatarMoeda(nota.valor_iss) : "Sim") : "—"}
                      </td>
                      {tipo === "emitidas" && (
                        <td>
                          {nota.no_sistema ? `Sistema (${nota.emissao_ref})` : nota.emitida_pelo_portal ? "Portal do governo" : "Fora do sistema"}
                          {nota.alertas.length > 0 && (
                            <div className="erro-texto erro-inteiro">Não bate: {nota.alertas.join("; ")}</div>
                          )}
                        </td>
                      )}
                      <td className="col-acoes">
                        <div className="celula-acoes">
                          <button className="secundario" onClick={() => baixarXml(nota)}>XML</button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="rodape-grade">
          <span><strong>{plural(validas.length, "nota válida", "notas válidas")}</strong></span>
          <span>Total <strong>{formatarMoeda(total)}</strong></span>
          {totalRetido > 0 && <span>ISS retido <strong>{formatarMoeda(totalRetido)}</strong></span>}
        </div>
      </div>
    </div>
  );
}
