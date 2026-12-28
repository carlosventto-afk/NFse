import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useAuth } from "../context/AuthContext";
import {
  EVENTO_PEDIDOS, aprovarPedidos, atualizarPedido, listarPedidos, obterConfiguracao, reabrirPedidos, recusarPedidos,
  salvarConfiguracao,
} from "../api/pedidosServico";
import { listarClientes } from "../api/clientes";
import type { Cliente, ModoEmissao, PedidoServico } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import PainelLateral from "../components/PainelLateral";
import { formatarData, formatarMoeda, plural } from "../lib/formato";
import { CLASSES_PILULA, ROTULOS_STATUS } from "../lib/status";

type Aba = "aguardando" | "recusado";

const ehClientePadrao = (nome: string | null) => !!nome && /^Cliente n[aã]o identificado/i.test(nome);

// A API aceita no maximo 500 ids por chamada (PedidosIdsIn).
const TAMANHO_LOTE = 500;

const mensagemDe = (e: unknown, padrao: string) => (e instanceof Error ? e.message : padrao);

export default function PedidosServicoPage() {
  const { payload } = useAuth();
  const ehAdmin = payload?.papel === "admin";
  const [aba, setAba] = useState<Aba>("aguardando");
  const [aguardando, setAguardando] = useState<PedidoServico[]>([]);
  const [recusados, setRecusados] = useState<PedidoServico[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [selecionados, setSelecionados] = useState<Set<string>>(new Set());
  const [modo, setModo] = useState<ModoEmissao | null>(null);
  const [modoIndisponivel, setModoIndisponivel] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const [clientes, setClientes] = useState<Cliente[]>([]);
  const [editando, setEditando] = useState<PedidoServico | null>(null);
  const [clienteId, setClienteId] = useState("");
  const [descricao, setDescricao] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erroPainel, setErroPainel] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    try {
      const [a, r] = await Promise.all([listarPedidos("aguardando"), listarPedidos("recusado")]);
      setAguardando(a);
      setRecusados(r);
      setSelecionados(new Set());
      window.dispatchEvent(new Event(EVENTO_PEDIDOS));
    } catch (e) {
      setErro(mensagemDe(e, "Não foi possível carregar os pedidos"));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => {
    carregar();
    obterConfiguracao().then((c) => setModo(c.modo_emissao)).catch(() => setModoIndisponivel(true));
    listarClientes().then(setClientes).catch(() => {});
  }, [carregar]);

  const visiveis = aba === "aguardando" ? aguardando : recusados;
  const todosMarcados = visiveis.length > 0 && visiveis.every((p) => selecionados.has(p.id));
  const total = useMemo(
    () => visiveis.filter((p) => selecionados.has(p.id)).reduce((soma, p) => soma + Number(p.valor), 0),
    [visiveis, selecionados],
  );

  function alternar(id: string) {
    setSelecionados((atual) => {
      const novo = new Set(atual);
      if (!novo.delete(id)) novo.add(id);
      return novo;
    });
  }

  function alternarTodos() {
    setSelecionados(todosMarcados ? new Set() : new Set(visiveis.map((p) => p.id)));
  }

  function trocarAba(nova: Aba) {
    setAba(nova);
    setSelecionados(new Set());
    setAviso(null);
  }

  async function executar(
    ids: string[], acao: (ids: string[]) => Promise<{ processadas: number; puladas: number }>,
    verbo: [string, string], falha: string,
  ) {
    setErro(null);
    setAviso(null);
    setOcupado(true);
    let processadas = 0;
    let puladas = 0;
    try {
      for (let i = 0; i < ids.length; i += TAMANHO_LOTE) {
        const r = await acao(ids.slice(i, i + TAMANHO_LOTE));
        processadas += r.processadas;
        puladas += r.puladas;
      }
      const partes = [`${plural(processadas, "pedido", "pedidos")} ${processadas === 1 ? verbo[0] : verbo[1]}`];
      if (puladas > 0) partes.push(`${plural(puladas, "pulado", "pulados")} (já tinham mudado de situação)`);
      setAviso(partes.join("; "));
    } catch (e) {
      const base = mensagemDe(e, falha);
      setErro(processadas > 0 ? `${base} (${plural(processadas, "pedido processado", "pedidos processados")} antes da falha)` : base);
    } finally {
      // Recarrega sempre: lotes anteriores podem ter sido gravados mesmo que um posterior falhe.
      await carregar();
      setOcupado(false);
    }
  }

  const aprovar = (ids: string[]) => executar(ids, aprovarPedidos, ["aprovado", "aprovados"], "Não foi possível aprovar os pedidos");
  const recusar = (ids: string[]) => executar(ids, recusarPedidos, ["recusado", "recusados"], "Não foi possível recusar os pedidos");
  const reabrir = (ids: string[]) => executar(ids, reabrirPedidos, ["reaberto", "reabertos"], "Não foi possível reabrir os pedidos");

  async function trocarModo(novo: ModoEmissao) {
    setErro(null);
    try {
      setModo((await salvarConfiguracao(novo)).modo_emissao);
    } catch (e) {
      setErro(mensagemDe(e, "Não foi possível alterar o modo de emissão"));
    }
  }

  function iniciarEdicao(pedido: PedidoServico) {
    setEditando(pedido);
    // Sem cliente (ou com o cliente padrão da importação) o seletor mostra o marcador desabilitado.
    setClienteId(pedido.cliente_id && !ehClientePadrao(pedido.cliente_nome) ? pedido.cliente_id : "");
    setDescricao(pedido.descricao ?? "");
    setErroPainel(null);
  }

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    if (!editando) return;
    setErroPainel(null);
    setSalvando(true);
    try {
      // Só envia o cliente quando a pessoa escolheu um de verdade: a API ignora null.
      const dados: { cliente_id?: string; descricao: string } = { descricao };
      if (clienteId && clienteId !== editando.cliente_id) dados.cliente_id = clienteId;
      await atualizarPedido(editando.id, dados);
      setEditando(null);
      await carregar();
    } catch (e) {
      setErroPainel(mensagemDe(e, "Não foi possível salvar o pedido"));
    } finally {
      setSalvando(false);
    }
  }

  const ids = [...selecionados];

  return (
    <div>
      <CabecalhoPagina
        titulo="Pedidos de Serviço"
        descricao="Vendas importadas que aguardam aprovação para virar NFS-e. A numeração só é reservada na aprovação."
        acoes={
          <div className="form-linha">
            <label htmlFor="modo_emissao">Modo de emissão</label>
            <select
              id="modo_emissao" value={modo ?? ""} disabled={!ehAdmin || modo === null}
              title={ehAdmin ? undefined : "Somente administradores alteram o modo"}
              onChange={(e) => trocarModo(e.target.value as ModoEmissao)}
            >
              {modo === null && <option value="" disabled>{modoIndisponivel ? "Indisponível" : "Carregando…"}</option>}
              <option value="manual">Manual</option>
              <option value="automatico">Automática</option>
            </select>
            <span className="ajuda">Automática: vendas novas já são emitidas. Manual: ficam aqui até você aprovar.</span>
            {modoIndisponivel && <span className="erro" role="alert">Não foi possível carregar o modo de emissão.</span>}
          </div>
        }
      />

      {aviso && <p className="aviso-ok" role="status">{aviso}</p>}
      {erro && <p className="erro" role="alert">{erro}</p>}

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar pedidos">
          {([["aguardando", "Aguardando", aguardando.length], ["recusado", "Recusados", recusados.length]] as const).map(
            ([chave, rotulo, qtd]) => (
              <button key={chave} role="tab" className="aba" aria-selected={aba === chave} onClick={() => trocarAba(chave)}>
                {rotulo}<span className="aba-contagem">{qtd}</span>
              </button>
            ),
          )}
        </div>

        {selecionados.size > 0 && (
          <div className="celula-acoes">
            <strong>{plural(selecionados.size, "selecionado", "selecionados")} · {formatarMoeda(total)}</strong>
            {aba === "aguardando" ? (
              <>
                <button disabled={ocupado} onClick={() => aprovar(ids)}>Aprovar selecionados</button>
                <button className="secundario" disabled={ocupado} onClick={() => recusar(ids)}>Recusar selecionados</button>
              </>
            ) : (
              <button disabled={ocupado} onClick={() => reabrir(ids)}>Reabrir selecionados</button>
            )}
          </div>
        )}

        {carregando ? (
          <div className="grade-vazia">Carregando pedidos…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>{aba === "aguardando" ? "Nenhum pedido aguardando aprovação." : "Nenhum pedido recusado."}</strong>
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>
                    <input type="checkbox" aria-label="Selecionar todos" checked={todosMarcados} onChange={alternarTodos} />
                  </th>
                  <th>Data</th><th>Valor</th><th>Bandeira</th><th>Produto</th><th>Cliente</th>
                  {aba === "recusado" && <th>Situação</th>}
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <input
                        type="checkbox" aria-label={`Selecionar pedido ${p.produto ?? p.id}`}
                        checked={selecionados.has(p.id)} onChange={() => alternar(p.id)}
                      />
                    </td>
                    <td className="col-secundaria">{formatarData(p.data_vencimento)}</td>
                    <td>{formatarMoeda(p.valor)}</td>
                    <td className="col-secundaria">{p.bandeira ?? "—"}</td>
                    <td>{p.produto ?? "—"}</td>
                    <td>{p.cliente_nome ?? "—"}</td>
                    {aba === "recusado" && (
                      <td><span className={`pilula ${CLASSES_PILULA[p.status] ?? ""}`}>{ROTULOS_STATUS[p.status] ?? p.status}</span></td>
                    )}
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        {aba === "aguardando" ? (
                          <>
                            <button className="secundario" onClick={() => iniciarEdicao(p)}>Editar</button>
                            <button className="acao-texto perigo" disabled={ocupado} onClick={() => recusar([p.id])}>Recusar</button>
                            <button disabled={ocupado} onClick={() => aprovar([p.id])}>Aprovar</button>
                          </>
                        ) : (
                          <button className="secundario" disabled={ocupado} onClick={() => reabrir([p.id])}>Reabrir</button>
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
          <span><strong>{plural(visiveis.length, "pedido", "pedidos")}</strong></span>
        </div>
      </div>

      {editando && (
        <PainelLateral
          titulo={editando.produto ?? "Pedido"}
          subtitulo={`${formatarMoeda(editando.valor)} · ${formatarData(editando.data_vencimento)}`}
          aoFechar={() => setEditando(null)}
          aoEnviar={salvar}
          rodape={
            <>
              <button type="submit" disabled={salvando}>{salvando ? "Salvando…" : "Salvar alterações"}</button>
              <button type="button" className="secundario" onClick={() => setEditando(null)}>Cancelar</button>
              {erroPainel && <span className="erro" role="alert">{erroPainel}</span>}
            </>
          }
        >
          <section className="grupo-campos">
            <h3>Tomador e serviço</h3>
            <div className="form-linha">
              <label htmlFor="pedido_cliente">Cliente</label>
              <select id="pedido_cliente" value={clienteId} onChange={(e) => setClienteId(e.target.value)}>
                <option value="" disabled>Não identificado (cliente padrão)</option>
                {clientes.filter((c) => c.ativo && !ehClientePadrao(c.nome)).map((c) => <option key={c.id} value={c.id}>{c.nome}</option>)}
              </select>
            </div>
            <div className="form-linha">
              <label htmlFor="pedido_descricao">Descrição do serviço</label>
              <textarea
                id="pedido_descricao" required maxLength={2000} rows={4} value={descricao}
                onChange={(e) => setDescricao(e.target.value)}
              />
            </div>
          </section>
        </PainelLateral>
      )}
    </div>
  );
}
