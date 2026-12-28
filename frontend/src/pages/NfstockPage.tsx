import { useEffect, useState, type FormEvent } from "react";
import { desligarNfstock, obterNfstock, reenviarNfstockComErro, salvarTokenNfstock, type SituacaoNfstock } from "../api/nfstock";
import CabecalhoPagina from "../components/CabecalhoPagina";

const dataHora = (iso: string) => new Date(iso).toLocaleString("pt-BR");

export default function NfstockPage() {
  const [situacao, setSituacao] = useState<SituacaoNfstock | null>(null);
  const [token, setToken] = useState("");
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
    </>
  );
}
