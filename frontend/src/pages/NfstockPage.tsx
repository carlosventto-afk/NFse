import { useEffect, useState, type FormEvent } from "react";
import { desligarNfstock, enviarHistoricoNfstock, obterNfstock, reenviarNfstockComErro, salvarTokenNfstock, type SituacaoNfstock } from "../api/nfstock";
import CabecalhoPagina from "../components/CabecalhoPagina";

const dataHora = (iso: string) => new Date(iso).toLocaleString("pt-BR");

export default function NfstockPage() {
  const [situacao, setSituacao] = useState<SituacaoNfstock | null>(null);
  const [token, setToken] = useState("");
  const [desde, setDesde] = useState("");
  const [trabalhando, setTrabalhando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  async function executar<T>(acao: () => Promise<T>, aoConcluir?: (r: T) => void) {
    setTrabalhando(true);
    setErro(null);
    setAviso(null);
    try {
      aoConcluir?.(await acao());
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível concluir a operação");
    } finally {
      setTrabalhando(false);
    }
  }

  useEffect(() => {
    executar(obterNfstock, setSituacao);
  }, []);

  function salvar(e: FormEvent) {
    e.preventDefault();
    executar(() => salvarTokenNfstock(token.trim()), (r) => {
      setSituacao(r);
      setToken("");
      setAviso("Token salvo. As notas emitidas daqui em diante serão enviadas ao NFstock.");
    });
  }

  function desligar() {
    if (!window.confirm("Desligar o envio ao NFstock? O token será apagado e as notas novas deixam de ser enviadas.")) return;
    executar(desligarNfstock, (r) => {
      setSituacao(r);
      setAviso("Integração desligada.");
    });
  }

  function reenviar() {
    executar(reenviarNfstockComErro, (r) => {
      setSituacao(r);
      setAviso("Notas com erro voltaram para a fila de envio.");
    });
  }

  function enviarHistorico() {
    const quando = desde ? `desde ${new Date(`${desde}T00:00:00`).toLocaleDateString("pt-BR")}` : "de todo o período";
    if (!window.confirm(`Enviar ao NFstock as notas já emitidas ${quando}? Elas entram na fila e vão aos poucos.`)) return;
    executar(() => enviarHistoricoNfstock(desde || null), (r) => {
      setSituacao(r);
      setAviso("Notas antigas colocadas na fila. Acompanhe pelos contadores acima.");
    });
  }

  const ligado = situacao?.configurado === true;

  return (
    <>
      <CabecalhoPagina
        titulo="NFstock"
        descricao="Envio automático das notas autorizadas e dos cancelamentos ao NFstock (Alterdata). Vale só para notas emitidas depois de ligar a integração."
      />
      {erro && <p className="erro" role="alert">{erro}</p>}
      {aviso && <p role="status">{aviso}</p>}

      {ligado && situacao && (
        <div className="tiles">
          <div className="tile"><span className="tile-valor">{situacao.pendentes}</span><span className="tile-rotulo">Na fila</span></div>
          <div className="tile"><span className="tile-valor">{situacao.enviadas}</span><span className="tile-rotulo">Aguardando o NFstock</span></div>
          <div className="tile"><span className="tile-valor">{situacao.confirmadas}</span><span className="tile-rotulo">Confirmadas</span></div>
          <div className={`tile${situacao.com_erro > 0 ? " tom-erro" : ""}`}><span className="tile-valor">{situacao.com_erro}</span><span className="tile-rotulo">Com erro</span></div>
        </div>
      )}

      <div className="painel">
        <div className="painel-titulo">
          <h2>{ligado ? "Integração ligada" : "Integração desligada"}</h2>
          {ligado && situacao?.ativo_desde && <span className="col-secundaria">desde {dataHora(situacao.ativo_desde)}</span>}
        </div>
        <form className="painel-corpo" onSubmit={salvar}>
          <div className="form-linha">
            <label htmlFor="token_nfstock">{ligado ? "Trocar o token" : "Token de integração"}</label>
            <input
              id="token_nfstock" type="password" autoComplete="off" required minLength={10} value={token}
              onChange={(e) => setToken(e.target.value)} placeholder={ligado ? "Cole o novo token" : "Cole o token"}
            />
            <span className="ajuda">
              No site do NFstock: Opções da Conta → aba Integração. O token fica cifrado e não é mostrado de novo.
            </span>
          </div>
          <div className="celula-acoes">
            <button type="submit" disabled={trabalhando || token.trim().length < 10}>
              {ligado ? "Salvar novo token" : "Ligar integração"}
            </button>
            {ligado && situacao && situacao.com_erro > 0 && (
              <button type="button" className="secundario" onClick={reenviar} disabled={trabalhando}>
                Reenviar as {situacao.com_erro} com erro
              </button>
            )}
            {ligado && (
              <button type="button" className="acao-texto perigo" onClick={desligar} disabled={trabalhando}>
                Desligar
              </button>
            )}
          </div>
        </form>
      </div>

      {ligado && (
        <div className="painel" style={{ marginTop: "1rem" }}>
          <div className="painel-titulo"><h2>Enviar notas já emitidas</h2></div>
          <div className="painel-corpo">
            <p className="ajuda">
              Coloca na fila as notas de antes da integração (NFS-e, NF-e e NFC-e, com os cancelamentos que o sistema tem guardados).
              Sem data, envia tudo. Pode demorar, porque o envio é feito aos poucos.
            </p>
            <div className="form-linha">
              <label htmlFor="desde_nfstock">A partir de (opcional)</label>
              <input id="desde_nfstock" type="date" value={desde} onChange={(e) => setDesde(e.target.value)} />
            </div>
            <div className="celula-acoes">
              <button type="button" onClick={enviarHistorico} disabled={trabalhando}>Enviar notas antigas</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
