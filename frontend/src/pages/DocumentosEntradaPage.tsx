import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  adicionarDestinatarioEntrada, listarDestinatariosEntrada, listarDocumentosEntrada, obterConfigEntrada,
  obterColetaEntrada, obterResumoEntrada, reenviarDocumentoEntrada, removerDestinatarioEntrada, salvarConfigEntrada,
  type ColetaEntrada, type ConfigEntrada, type DestinatarioEntrada, type DocumentoEntrada, type PaginaDocumentosEntrada, type ResumoEntrada,
} from "../api/documentosEntrada";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { formatarData, formatarMoeda } from "../lib/formato";

const dataHora = (iso: string | null) => (iso ? new Date(iso).toLocaleString("pt-BR") : "—");

function situacaoDe(d: DocumentoEntrada): string {
  if (d.excluido_em) return "XML apagado";
  if (d.enviado_em) return `Enviado · apaga em ${formatarData(d.excluir_em)}`;
  if (d.situacao_xml === "sem_xml_completo") return "Sem XML completo";
  if (d.situacao_xml === "resumo") return "Aguardando o XML completo";
  return "Guardado, aguardando o prazo";
}

export default function DocumentosEntradaPage() {
  const [config, setConfig] = useState<ConfigEntrada | null>(null);
  const [destinatarios, setDestinatarios] = useState<DestinatarioEntrada[]>([]);
  const [resumo, setResumo] = useState<ResumoEntrada | null>(null);
  const [coleta, setColeta] = useState<ColetaEntrada[]>([]);
  const [pagina, setPagina] = useState<PaginaDocumentosEntrada | null>(null);
  const [tipo, setTipo] = useState("");
  const [situacao, setSituacao] = useState("");
  const [numeroPagina, setNumeroPagina] = useState(1);
  const [email, setEmail] = useState("");
  const [trabalhando, setTrabalhando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  async function executar<T>(acao: () => Promise<T>, aoConcluir?: (r: T) => void) {
    setTrabalhando(true);
    setErro(null);
    setAviso(null);
    try {
      // Em duas linhas: `aoConcluir?.(await acao())` nem chama acao() quando aoConcluir e omitido.
      const resultado = await acao();
      aoConcluir?.(resultado);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível concluir a operação");
    } finally {
      setTrabalhando(false);
    }
  }

  const carregarLista = useCallback(
    () => listarDocumentosEntrada({ tipo, situacao, pagina: numeroPagina }).then(setPagina),
    [tipo, situacao, numeroPagina],
  );

  const carregarTudo = useCallback(async () => {
    const [c, d, r, col] = await Promise.all([
      obterConfigEntrada(), listarDestinatariosEntrada(), obterResumoEntrada(), obterColetaEntrada(),
    ]);
    setColeta(col);
    setConfig(c);
    setDestinatarios(d);
    setResumo(r);
  }, []);

  useEffect(() => {
    executar(carregarTudo);
  }, [carregarTudo]);

  useEffect(() => {
    executar(carregarLista);
  }, [carregarLista]);

  function salvarConfig(e: FormEvent) {
    e.preventDefault();
    if (!config) return;
    executar(() => salvarConfigEntrada(config), (c) => {
      setConfig(c);
      setAviso(c.ativa ? "Configuração salva. A coleta começa nos próximos minutos." : "Configuração salva (coleta desligada).");
    });
  }

  function adicionar(e: FormEvent) {
    e.preventDefault();
    executar(() => adicionarDestinatarioEntrada(email.trim()), async () => {
      setEmail("");
      setDestinatarios(await listarDestinatariosEntrada());
      setAviso("Enviamos um e-mail de confirmação. O endereço só passa a receber os XMLs depois de confirmar.");
    });
  }

  function remover(d: DestinatarioEntrada) {
    if (!window.confirm(`Remover ${d.email} dos destinatários?`)) return;
    executar(() => removerDestinatarioEntrada(d.id), async () => setDestinatarios(await listarDestinatariosEntrada()));
  }

  function reenviar(d: DocumentoEntrada) {
    executar(() => reenviarDocumentoEntrada(d.id), async () => {
      setAviso("O XML voltou para a fila de envio por e-mail.");
      await Promise.all([carregarLista(), carregarTudo()]);
    });
  }

  const totalPaginas = pagina ? Math.max(1, Math.ceil(pagina.total / 50)) : 1;

  return (
    <>
      <CabecalhoPagina
        titulo="Notas de entrada"
        descricao="NF-e e CT-e recebidos pela empresa: o sistema coleta na SEFAZ (registrando a Ciência da Operação das NF-e), guarda o XML pelo prazo escolhido, envia por e-mail e depois apaga."
      />
      {erro && <p className="erro" role="alert">{erro}</p>}
      {aviso && <p role="status">{aviso}</p>}

      {coleta.filter((c) => c.ultimo_erro).map((c) => (
        <p key={c.tipo} className="erro" role="alert">
          Coleta de {c.tipo === "nfe" ? "NF-e" : "CT-e"}: {c.ultimo_erro} (próxima tentativa {dataHora(c.proxima_consulta_em)})
        </p>
      ))}

      {resumo && (
        <div className="tiles">
          <div className="tile"><span className="tile-valor">{resumo.coletados}</span><span className="tile-rotulo">Coletados</span></div>
          <div className="tile"><span className="tile-valor">{resumo.aguardando_prazo}</span><span className="tile-rotulo">Aguardando o prazo</span></div>
          <div className="tile"><span className="tile-valor">{resumo.enviados}</span><span className="tile-rotulo">Enviados</span></div>
          <div className="tile"><span className="tile-valor">{resumo.excluidos}</span><span className="tile-rotulo">XML apagado</span></div>
          <div className={`tile${resumo.com_erro > 0 ? " tom-erro" : ""}`}><span className="tile-valor">{resumo.com_erro}</span><span className="tile-rotulo">Com erro</span></div>
          <div className={`tile${resumo.sem_xml_completo > 0 ? " tom-erro" : ""}`}><span className="tile-valor">{resumo.sem_xml_completo}</span><span className="tile-rotulo">Sem XML completo</span></div>
        </div>
      )}

      <div className="painel">
        <div className="painel-titulo"><h2>Quem recebe os XMLs</h2></div>
        <div className="painel-corpo">
          <p className="ajuda">
            Contador, a própria empresa ou outros e-mails. Quem recebe guarda os arquivos: o sistema é só um depósito temporário.
            Cada endereço precisa confirmar pelo link que recebe por e-mail.
          </p>
          {destinatarios.length > 0 && (
            <ul>
              {destinatarios.map((d) => (
                <li key={d.id}>
                  {d.email} — {d.confirmado ? "confirmado" : "aguardando confirmação"}{" "}
                  <button type="button" className="acao-texto perigo" onClick={() => remover(d)} disabled={trabalhando}>Remover</button>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={adicionar}>
            <div className="form-linha">
              <label htmlFor="email_destinatario">Adicionar e-mail</label>
              <input id="email_destinatario" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="celula-acoes">
              <button type="submit" disabled={trabalhando || !email.trim()}>Adicionar e enviar confirmação</button>
            </div>
          </form>
        </div>
      </div>

      {config && (
        <form className="painel" style={{ marginTop: "1rem" }} onSubmit={salvarConfig}>
          <div className="painel-titulo"><h2>{coleta.length > 0 ? "Coleta ligada" : "Coleta desligada"}</h2></div>
          <div className="painel-corpo">
            <div className="form-linha">
              <label>
                <input type="checkbox" checked={config.ativa} onChange={(e) => setConfig({ ...config, ativa: e.target.checked })} />{" "}
                Coletar NF-e e CT-e de entrada (exige um destinatário confirmado). A primeira consulta traz o que a SEFAZ ainda guarda e registra a Ciência da Operação das NF-e recebidas.
              </label>
            </div>
            <div className="form-linha">
              <label htmlFor="dias_guarda">Dias guardando o XML antes de enviar por e-mail</label>
              <input id="dias_guarda" type="number" min={0} max={365} required value={config.dias_guarda}
                onChange={(e) => setConfig({ ...config, dias_guarda: Number(e.target.value) })} />
            </div>
            <div className="form-linha">
              <label htmlFor="dias_pos_envio">Dias até apagar o XML depois de enviado</label>
              <input id="dias_pos_envio" type="number" min={0} max={365} required value={config.dias_pos_envio}
                onChange={(e) => setConfig({ ...config, dias_pos_envio: Number(e.target.value) })} />
              {config.dias_pos_envio === 0 && (
                <span className="ajuda erro">Com 0 o XML é apagado logo após o envio e não sobra margem para um e-mail que não chegou.</span>
              )}
              <span className="ajuda">Mudar os prazos vale só para os próximos envios; o que já foi enviado mantém a data de exclusão.</span>
            </div>
            <div className="celula-acoes"><button type="submit" disabled={trabalhando}>Salvar</button></div>
          </div>
        </form>
      )}

      <div className="painel" style={{ marginTop: "1rem" }}>
        <div className="painel-titulo">
          <h2>Documentos</h2>
          <span className="col-secundaria">
            <select aria-label="Tipo" value={tipo} onChange={(e) => { setTipo(e.target.value); setNumeroPagina(1); }}>
              <option value="">NF-e e CT-e</option><option value="nfe">NF-e</option><option value="cte">CT-e</option>
            </select>{" "}
            <select aria-label="Situação" value={situacao} onChange={(e) => { setSituacao(e.target.value); setNumeroPagina(1); }}>
              <option value="">Todas as situações</option>
              <option value="completo">XML guardado</option>
              <option value="resumo">Aguardando XML completo</option>
              <option value="enviado">Enviados</option>
              <option value="excluido">XML apagado</option>
              <option value="com_erro">Com erro</option>
              <option value="sem_xml_completo">Sem XML completo</option>
            </select>
          </span>
        </div>
        {pagina && pagina.itens.length === 0 ? (
          <p className="painel-corpo">Nenhum documento coletado ainda.</p>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Tipo</th><th>Emitente</th><th>Emissão</th><th className="col-valor">Valor</th><th>Situação</th><th>Problema</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {pagina?.itens.map((d) => (
                  <tr key={d.id}>
                    <td>{d.tipo === "nfe" ? "NF-e" : "CT-e"}{d.cancelada ? " (cancelada)" : ""}</td>
                    <td title={d.chave_acesso}>{d.emitente_nome ?? d.emitente_cnpj ?? d.chave_acesso}</td>
                    <td>{d.emitida_em ? dataHora(d.emitida_em) : "—"}</td>
                    <td className="col-valor">{formatarMoeda(d.valor)}</td>
                    <td>{situacaoDe(d)}</td>
                    <td className="erro">{d.envio_erro ?? d.ciencia_erro ?? ""}</td>
                    <td className="col-acoes">
                      {!d.excluido_em && d.situacao_xml === "completo" && (
                        <button type="button" className="acao-texto" onClick={() => reenviar(d)} disabled={trabalhando}>Reenviar</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pagina && totalPaginas > 1 && (
          <div className="celula-acoes">
            <button type="button" className="secundario" disabled={numeroPagina <= 1 || trabalhando} onClick={() => setNumeroPagina(numeroPagina - 1)}>Anterior</button>
            <span>Página {numeroPagina} de {totalPaginas}</span>
            <button type="button" className="secundario" disabled={numeroPagina >= totalPaginas || trabalhando} onClick={() => setNumeroPagina(numeroPagina + 1)}>Próxima</button>
          </div>
        )}
      </div>
    </>
  );
}
