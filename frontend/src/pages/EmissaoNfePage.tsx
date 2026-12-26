import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, FileClock, Plus, TriangleAlert } from "lucide-react";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { formatarMoeda } from "../lib/formato";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { listarClientes } from "../api/clientes";
import { corrigirEmissaoNfe, criarEmissaoNfe, obterEmissaoNfe } from "../api/emissoesNfe";
import type { DadosItemNfe } from "../api/emissoesNfe";
import { listarFormasPagamento } from "../api/formasPagamento";
import { listarProdutos } from "../api/produtos";
import { obterEmpresaAtiva } from "../api/empresas";
import type { Cliente, DadosFormNfe, EmissaoNfe, FormaPagamento, Produto } from "../api/types";
import { textoErros } from "../lib/erros";
import { useAuth } from "../context/AuthContext";
import { useRascunhoNfe } from "../hooks/useRascunhoNfe";
import { chaveRascunho, formularioVazio, lerLocal, type CopiaLocal } from "../lib/rascunhoLocal";
import ComboBox from "../components/ComboBox";
import { FRETE, PAGAMENTO, PRESENCA, PRESENCA_NFCE } from "../lib/nfe";

type LinhaItem = DadosItemNfe & { chave: string };

function linhaVazia(): LinhaItem {
  return {
    chave: crypto.randomUUID(),
    produto_id: "", quantidade: "1",
    valor_unitario_override: null, cfop_override: null, aliquota_interna_destino: null,
  };
}

function hora(data: Date): string {
  return data.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

function quandoFoiSalvo(iso: string): string {
  const data = new Date(iso);
  const hoje = new Date().toDateString() === data.toDateString();
  return hoje ? `de hoje às ${hora(data)}` : `de ${data.toLocaleDateString("pt-BR")} às ${hora(data)}`;
}

function formatarDocumento(doc: string | null): string | undefined {
  if (!doc) return undefined;
  return doc.length > 11
    ? doc.replace(/(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})/, "$1.$2.$3/$4-$5")
    : doc.replace(/(\d{3})(\d{3})(\d{3})(\d{2})/, "$1.$2.$3-$4");
}

interface Props {
  // 55 = NF-e (destinatário obrigatório); 65 = NFC-e (cupom ao consumidor, cliente opcional).
  modelo: 55 | 65;
}

/** Dados da nota rejeitada no formato do formulario. O preco vai como
 * override: e o preco congelado na criacao da nota. */
function dadosDaNota(nota: EmissaoNfe): DadosFormNfe {
  // "8.9000" -> "8.90"; casas alem de 2 so quando existem ("1.2345").
  const decimal = (v: string | null) => {
    if (v === null) return null;
    const texto = String(Number(v));
    const casas = texto.split(".")[1]?.length ?? 0;
    return casas >= 2 ? texto : Number(v).toFixed(2);
  };
  return {
    cliente_id: nota.cliente_id,
    itens: nota.itens.map((item) => ({
      produto_id: item.produto_id,
      quantidade: String(Number(item.quantidade)),
      valor_unitario_override: decimal(item.valor_unitario),
      cfop_override: item.cfop,
      aliquota_interna_destino: decimal(item.aliquota_interna_destino),
    })),
    natureza_operacao: nota.natureza_operacao,
    indicador_presenca: nota.indicador_presenca,
    modalidade_frete: nota.modalidade_frete,
    forma_pagamento: nota.forma_pagamento,
    nome_pagamento: nota.nome_pagamento,
    informacoes_complementares: nota.informacoes_complementares ?? "",
  };
}

export default function EmissaoNfePage({ modelo }: Props) {
  const nfce = modelo === 65;
  const nomeNota = nfce ? "NFC-e" : "NF-e";
  const linkNotas = `/notas?documento=${nfce ? "nfce" : "nfe"}`;
  const [clientes, setClientes] = useState<Cliente[]>([]);
  const [produtos, setProdutos] = useState<Produto[]>([]);
  const [carregando, setCarregando] = useState(true);
  // Ambiente deste modelo (NF-e e NFC-e têm o seu): selo para ninguém emitir no errado.
  const [ambienteModelo, setAmbienteModelo] = useState<string | null>(null);

  const [clienteId, setClienteId] = useState<string | null>(null);
  const [itens, setItens] = useState<LinhaItem[]>([linhaVazia()]);
  const [naturezaOperacao, setNaturezaOperacao] = useState("VENDA DE MERCADORIA");
  const [presenca, setPresenca] = useState(1);
  const [frete, setFrete] = useState(9);
  const [pagamento, setPagamento] = useState(nfce ? "01" : "17");
  // Formas cadastradas da empresa; formaId e a escolhida (pagamento guarda o tPag dela).
  const [formas, setFormas] = useState<FormaPagamento[]>([]);
  const [formaId, setFormaId] = useState("");
  const nomePagamentoPreferido = useRef<string | null>(null);
  const [informacoes, setInformacoes] = useState("");

  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [sucesso, setSucesso] = useState<string | null>(null);

  // Rascunho: copia local automatica + "Salvar rascunho" no servidor.
  const { payload } = useAuth();
  const [parametros, setParametros] = useSearchParams();
  // ?nota=<id>: corrigir uma nota rejeitada (mesma serie/numero). Nesse
  // modo nao ha rascunho: a nota ja existe no servidor.
  const notaId = parametros.get("nota");
  const [notaCorrigida, setNotaCorrigida] = useState<EmissaoNfe | null>(null);
  const navegar = useNavigate();
  const rascunhoInicial = notaId ? null : parametros.get("rascunho");
  const rascunho = useRascunhoNfe(modelo, rascunhoInicial);
  // So registra alteracoes depois de decidir o que abrir (copia local,
  // rascunho do servidor ou nota em branco) -- senao o formulario vazio
  // sobrescreveria a copia antes de a pessoa escolher "Continuar".
  const [pronto, setPronto] = useState(false);
  const ignorarProximoRegistro = useRef(true);
  const [copiaNova, setCopiaNova] = useState<CopiaLocal | null>(null);
  const [avisoLocalMaisNovo, setAvisoLocalMaisNovo] = useState(false);
  const [erroRascunho, setErroRascunho] = useState<string | null>(null);
  const [salvandoRascunho, setSalvandoRascunho] = useState(false);

  useEffect(() => {
    // Sem a lista de formas o select cai nos codigos fixos: nao impede emitir.
    Promise.all([listarClientes(), listarProdutos(), listarFormasPagamento().catch(() => [])])
      .then(([clientesCarregados, produtosCarregados, formasCarregadas]) => {
        setClientes(clientesCarregados);
        setProdutos(produtosCarregados.filter((p) => p.ativo));
        setFormas(formasCarregadas.filter((f) => f.ativo));
      })
      .catch(() => setErro("Não foi possível carregar clientes e produtos."))
      .finally(() => setCarregando(false));
    obterEmpresaAtiva()
      .then((empresa) => setAmbienteModelo((nfce ? empresa.ambiente_nfce : empresa.ambiente_nfe) ?? empresa.ambiente))
      .catch(() => setAmbienteModelo(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function aplicarDados(dados: DadosFormNfe) {
    setClienteId(dados.cliente_id);
    setItens(dados.itens.length > 0
      ? dados.itens.map((item) => ({ ...item, chave: crypto.randomUUID() }))
      : [linhaVazia()]);
    setNaturezaOperacao(dados.natureza_operacao);
    setPresenca(dados.indicador_presenca);
    setFrete(dados.modalidade_frete);
    setPagamento(dados.forma_pagamento);
    setFormaId(dados.forma_pagamento_id ?? "");
    nomePagamentoPreferido.current = dados.nome_pagamento ?? null;
    setInformacoes(dados.informacoes_complementares ?? "");
  }

  useEffect(() => {
    if (notaId) {
      obterEmissaoNfe(notaId)
        .then((nota) => {
          setNotaCorrigida(nota);
          if (nota.status !== "rejeitada" || nota.protocolo_autorizacao) {
            setErro("Esta nota não pode mais ser corrigida: só notas rejeitadas (sem uso denegado) podem ser reenviadas.");
          }
          aplicarDados(dadosDaNota(nota));
        })
        .catch(() => setErro("Não foi possível abrir a nota para correção."))
        .finally(() => setPronto(true));
      return;
    }
    if (rascunhoInicial) {
      rascunho.carregar()
        .then((carga) => {
          if (carga) aplicarDados(carga.dados);
          setAvisoLocalMaisNovo(carga?.origem === "local_mais_novo");
        })
        .catch(() => setErroRascunho("Não foi possível abrir o rascunho."))
        .finally(() => setPronto(true));
      return;
    }
    const copia = payload?.empresa_id && payload.sub
      ? lerLocal(chaveRascunho(payload.empresa_id, payload.sub, modelo, "novo"))
      : null;
    if (copia && !formularioVazio(copia.dados)) setCopiaNova(copia);
    else setPronto(true);
    // So na abertura da tela.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const clienteSelecionado = clientes.find((c) => c.id === clienteId) ?? null;
  // Sem a UF da propria empresa disponivel aqui, nao da pra detectar venda
  // interestadual automaticamente -- usa o melhor indicio que a tela tem:
  // destinatario sem inscricao estadual (nao contribuinte) e quando o DIFAL
  // mais tipicamente se aplica.
  const mostrarAliquotaDifal = !nfce && Boolean(clienteSelecionado && !clienteSelecionado.inscricao_estadual);
  // A NF-e exige o endereço completo do destinatário; avisar antes de emitir
  // poupa uma nota recusada.
  const faltasEndereco = clienteSelecionado && !nfce
    ? ([
        ["logradouro", clienteSelecionado.logradouro], ["número", clienteSelecionado.numero],
        ["bairro", clienteSelecionado.bairro], ["município", clienteSelecionado.municipio_ibge],
      ] as const).filter(([, valor]) => !valor?.trim()).map(([rotulo]) => rotulo)
    : [];

  function atualizarItem(chave: string, campo: keyof DadosItemNfe, valor: string | null) {
    setItens((atual) => atual.map((item) => (item.chave === chave ? { ...item, [campo]: valor } : item)));
  }

  function adicionarItem() {
    setItens((atual) => [...atual, linhaVazia()]);
  }

  function removerItem(chave: string) {
    setItens((atual) => (atual.length > 1 ? atual.filter((item) => item.chave !== chave) : atual));
  }

  function produtoDoItem(produtoId: string): Produto | null {
    return produtos.find((p) => p.id === produtoId) ?? null;
  }

  const total = useMemo(
    () =>
      itens.reduce((soma, item) => {
        const produto = produtoDoItem(item.produto_id);
        const preco = item.valor_unitario_override
          ? Number(item.valor_unitario_override.replace(",", "."))
          : Number(produto?.valor_unitario_padrao ?? 0);
        const qtd = Number(item.quantidade.replace(",", ".")) || 0;
        return soma + preco * qtd;
      }, 0),
    [itens, produtos],
  );

  function dadosDoFormulario(): DadosFormNfe {
    return {
      cliente_id: clienteId,
      itens: itens.map(({ chave: _chave, ...resto }) => resto),
      natureza_operacao: naturezaOperacao,
      indicador_presenca: presenca,
      modalidade_frete: nfce ? 9 : frete,
      forma_pagamento: pagamento,
      forma_pagamento_id: formaId || null,
      informacoes_complementares: informacoes,
    };
  }

  // Escolha invalida (nada escolhido, rascunho antigo so com o codigo, forma
  // inativada): reseleciona pelo nome da nota corrigida, senao pelo tPag, senao a primeira.
  useEffect(() => {
    if (formas.length === 0 || formas.some((f) => f.id === formaId)) return;
    const preferida = formas.find((f) => f.nome === nomePagamentoPreferido.current)
      ?? formas.find((f) => f.codigo_tpag === pagamento)
      ?? formas[0];
    setFormaId(preferida.id);
    setPagamento(preferida.codigo_tpag);
  }, [formas, formaId, pagamento]);

  const quantidadeItens = itens.filter((item) => item.produto_id).length;
  const resumoRascunho = `${nomeNota} · ${quantidadeItens} ${quantidadeItens === 1 ? "item" : "itens"} · ${formatarMoeda(total)}`;

  useEffect(() => {
    if (!pronto || notaId) return;
    if (ignorarProximoRegistro.current) {
      ignorarProximoRegistro.current = false;
      return;
    }
    rascunho.registrar(dadosDoFormulario(), resumoRascunho);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronto, clienteId, itens, naturezaOperacao, presenca, frete, pagamento, formaId, informacoes]);

  // A URL acompanha o rascunho salvo: recarregar a pagina reabre o mesmo.
  useEffect(() => {
    if (rascunho.rascunhoId && rascunho.rascunhoId !== parametros.get("rascunho")) {
      setParametros({ rascunho: rascunho.rascunhoId }, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rascunho.rascunhoId]);

  function limparFormulario() {
    setClienteId(null);
    setItens([linhaVazia()]);
    setInformacoes("");
  }

  function continuarCopia() {
    if (copiaNova) aplicarDados(copiaNova.dados);
    setCopiaNova(null);
    setPronto(true);
  }

  function descartarCopia() {
    rascunho.descartarLocal();
    setCopiaNova(null);
    setPronto(true);
  }

  function descartarSumido() {
    rascunho.descartarLocal();
    ignorarProximoRegistro.current = true;
    limparFormulario();
    setAvisoLocalMaisNovo(false);
    setParametros({}, { replace: true });
  }

  async function salvarRascunho(comoNovo = false) {
    setErroRascunho(null);
    setSalvandoRascunho(true);
    rascunho.registrar(dadosDoFormulario(), resumoRascunho);
    try {
      if (comoNovo) await rascunho.salvarComoNovo();
      else await rascunho.salvarNoServidor();
      setAvisoLocalMaisNovo(false);
    } catch {
      setErroRascunho("Não foi possível salvar no servidor. O preenchimento continua salvo neste computador.");
    } finally {
      setSalvandoRascunho(false);
    }
  }

  async function enviar() {
    if (!clienteId && !nfce) {
      setErro("Selecione o destinatário da nota.");
      return;
    }
    if (itens.some((item) => !item.produto_id)) {
      setErro("Escolha o produto em todos os itens.");
      return;
    }
    setErro(null);
    setSucesso(null);
    setEnviando(true);
    if (notaId) {
      try {
        await corrigirEmissaoNfe(notaId, { modelo, ...dadosDoFormulario() });
        navegar(`/notas?documento=${nfce ? "nfce" : "nfe"}`);
      } catch (e) {
        setErro(e instanceof Error ? e.message : "Não foi possível reenviar a nota");
      } finally {
        setEnviando(false);
      }
      return;
    }
    // Nenhuma gravacao atrasada pode recriar o rascunho depois da emissao.
    rascunho.encerrar();
    try {
      const emissao = await criarEmissaoNfe({
        modelo, ...dadosDoFormulario(), rascunho_id: rascunho.rascunhoId,
      });
      setSucesso(`${nomeNota} ${emissao.serie}/${emissao.numero} criada e enviada para emissão.`);
      rascunho.descartarLocal();
      ignorarProximoRegistro.current = true;
      limparFormulario();
      setAvisoLocalMaisNovo(false);
      if (rascunhoInicial) setParametros({}, { replace: true });
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível criar a emissão");
      // 409: o rascunho ja virou nota (ou foi excluido). A tela se desliga
      // dele; emitir de novo passa a ser decisao explicita de quem esta aqui.
      if (e instanceof ApiError && e.status === 409) rascunho.desvincular();
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="pagina-emissao">
      <CabecalhoPagina
        titulo={notaId
          ? `Corrigir ${nomeNota}${notaCorrigida ? ` ${notaCorrigida.serie}/${notaCorrigida.numero}` : ""}`
          : `Emitir ${nomeNota}`}
        acoes={ambienteModelo && (
          ambienteModelo === "producao"
            ? <span className="selo-emissao" title={`${nomeNota} emitida aqui tem valor fiscal`}>Produção</span>
            : <span className="selo-emissao homologacao" title={`Ambiente de testes da ${nomeNota}`}>Homologação — sem valor fiscal</span>
        )}
        descricao={notaId
          ? <>
              Corrija os dados e reenvie: a nota mantém a série e o número.
              {notaCorrigida?.erros && <> Motivo da rejeição: <strong>{textoErros(notaCorrigida.erros)}</strong>.</>}
            </>
          : nfce
          ? <>Cupom fiscal eletrônico (modelo 65) para venda ao consumidor final, dentro do estado. Acompanhe em <Link to="/notas?documento=nfce">Gestão de notas</Link>.</>
          : <>Nota fiscal de mercadorias (modelo 55). A nota entra na fila normal de emissão; acompanhe em <Link to="/notas?documento=nfe">Gestão de notas</Link>.</>}
      />

      {copiaNova && (
        <div className="faixa faixa-atencao" role="status">
          <FileClock size={20} aria-hidden="true" />
          <div>
            <strong>Você tem uma nota não emitida, {quandoFoiSalvo(copiaNova.salvo_em)}</strong>
            <p>O preenchimento foi salvo neste computador.</p>
          </div>
          <div className="faixa-acao botoes-faixa">
            <button type="button" onClick={continuarCopia}>Continuar</button>
            <button type="button" className="secundario" onClick={descartarCopia}>Descartar</button>
          </div>
        </div>
      )}

      {rascunho.estado === "sumiu" && (
        <div className="faixa faixa-erro" role="status">
          <TriangleAlert size={20} aria-hidden="true" />
          <div>
            <strong>Este rascunho foi emitido ou excluído por outra pessoa</strong>
            <p>Confira em <Link to={linkNotas}>Gestão de notas</Link> antes de emitir de novo.</p>
          </div>
          <div className="faixa-acao botoes-faixa">
            <button type="button" className="secundario" onClick={descartarSumido}>Descartar</button>
            <button type="button" onClick={() => salvarRascunho(true)}>Salvar como novo rascunho</button>
          </div>
        </div>
      )}

      {avisoLocalMaisNovo && rascunho.estado !== "sumiu" && (
        <div className="faixa faixa-atencao" role="status">
          <FileClock size={20} aria-hidden="true" />
          <div>
            <strong>Rascunho aberto com alterações deste computador ainda não enviadas</strong>
            <p>Elas vão para o servidor na próxima sincronização ou ao clicar em Salvar rascunho.</p>
          </div>
        </div>
      )}

      {sucesso && (
        <div className="faixa faixa-ok" role="status">
          <CheckCircle2 size={20} aria-hidden="true" />
          <div><strong>{sucesso}</strong></div>
          <Link to={linkNotas} className="acao-texto botao-link faixa-acao">Ver em Gestão de notas</Link>
        </div>
      )}

      <section className="secao-emissao">
        <h2>{nfce ? "Consumidor" : "Destinatário"}</h2>
        <div className="form-linha">
          <label htmlFor="cliente">
            Cliente{nfce && <span className="exemplo-campo">opcional</span>}
          </label>
          <ComboBox
            id="cliente"
            itens={clientes.map((c) => ({
              id: c.id, rotulo: c.nome, subRotulo: formatarDocumento(c.cpf_cnpj),
            }))}
            valorId={clienteId}
            aoSelecionar={setClienteId}
            marcador={carregando ? "Carregando clientes..." : "Buscar cliente por nome ou CPF/CNPJ"}
          />
          {nfce && !clienteSelecionado && (
            <span className="ajuda">Sem cliente, o cupom sai para consumidor não identificado.</span>
          )}
        </div>

        {clienteSelecionado && (
          <div className="resumo-tomador">
            <div className="resumo-tomador-dados">
              <strong>{clienteSelecionado.nome}</strong>
              <span>
                {formatarDocumento(clienteSelecionado.cpf_cnpj) ?? "Sem CPF/CNPJ cadastrado"}
                {clienteSelecionado.uf && ` · ${clienteSelecionado.uf}`}
                {!clienteSelecionado.inscricao_estadual && " · sem inscrição estadual (não contribuinte)"}
              </span>
            </div>
            <button type="button" className="secundario" onClick={() => setClienteId(null)}>
              Trocar
            </button>
          </div>
        )}
        {faltasEndereco.length > 0 && (
          <div className="faixa faixa-atencao" role="status">
            <TriangleAlert size={18} aria-hidden="true" />
            <div>
              <strong>Endereço do cliente incompleto</strong>
              <p>Falta {faltasEndereco.join(", ")}. A SEFAZ recusa NF-e sem o endereço completo do destinatário.</p>
            </div>
            <Link to="/clientes" className="acao-texto botao-link faixa-acao">Completar cadastro</Link>
          </div>
        )}
        {!nfce && !carregando && clientes.length === 0 && (
          <p className="ajuda">
            Nenhum cliente cadastrado ainda. Cadastre um em <Link to="/clientes">Clientes</Link>.
          </p>
        )}
      </section>

      <section className="secao-emissao">
        <div className="rotulo-com-acao">
          <h2>Itens</h2>
          <button type="button" className="acao-texto" onClick={adicionarItem}><Plus size={16} aria-hidden="true" />Adicionar item</button>
        </div>

        {produtos.length === 0 && !carregando ? (
          <p className="ajuda">
            Nenhum produto ativo cadastrado. Cadastre em <Link to="/produtos">Produtos</Link> antes de emitir.
          </p>
        ) : (
          itens.map((item, indice) => {
            const produto = produtoDoItem(item.produto_id);
            return (
              <div key={item.chave} className="expansor" style={{ marginTop: indice === 0 ? 0 : undefined, paddingTop: indice === 0 ? 0 : undefined, borderTop: indice === 0 ? "none" : undefined }}>
                <div className="rotulo-com-acao">
                  <label htmlFor={`produto-${item.chave}`}>Item {indice + 1}</label>
                  {itens.length > 1 && (
                    <button type="button" className="link-acao" onClick={() => removerItem(item.chave)}>Remover</button>
                  )}
                </div>
                <ComboBox
                  id={`produto-${item.chave}`}
                  itens={produtos.map((p) => ({ id: p.id, rotulo: p.descricao, subRotulo: p.codigo_interno }))}
                  valorId={item.produto_id || null}
                  aoSelecionar={(id) => atualizarItem(item.chave, "produto_id", id ?? "")}
                  marcador="Buscar produto por descrição ou código"
                />
                <div className="linha-campos" style={{ marginTop: "0.6rem" }}>
                  <div className="form-linha">
                    <label htmlFor={`qtd-${item.chave}`}>Quantidade</label>
                    <input
                      id={`qtd-${item.chave}`} required inputMode="decimal" value={item.quantidade}
                      onChange={(e) => atualizarItem(item.chave, "quantidade", e.target.value)}
                    />
                  </div>
                  <div className="form-linha">
                    <label htmlFor={`valor-${item.chave}`}>
                      Valor unitário{produto?.valor_unitario_padrao ? " (padrão do produto)" : ""}
                    </label>
                    <input
                      id={`valor-${item.chave}`} inputMode="decimal"
                      placeholder={produto?.valor_unitario_padrao ?? "obrigatório — produto sem preço padrão"}
                      value={item.valor_unitario_override ?? ""}
                      onChange={(e) => atualizarItem(item.chave, "valor_unitario_override", e.target.value || null)}
                    />
                  </div>
                  <div className="form-linha">
                    <label htmlFor={`cfop-${item.chave}`}>
                      CFOP{produto ? ` (padrão ${produto.cfop_padrao})` : ""}
                    </label>
                    <input
                      id={`cfop-${item.chave}`} maxLength={4}
                      placeholder={produto?.cfop_padrao}
                      value={item.cfop_override ?? ""}
                      onChange={(e) => atualizarItem(item.chave, "cfop_override", e.target.value || null)}
                    />
                  </div>
                </div>
                {mostrarAliquotaDifal && (
                  <div className="form-linha" style={{ marginTop: "0.6rem" }}>
                    <label htmlFor={`aliquota-${item.chave}`}>Alíquota interna de ICMS na UF do destinatário (%)</label>
                    <input
                      id={`aliquota-${item.chave}`} inputMode="decimal" style={{ maxWidth: "140px" }}
                      value={item.aliquota_interna_destino ?? ""}
                      onChange={(e) => atualizarItem(item.chave, "aliquota_interna_destino", e.target.value || null)}
                    />
                    <span className="ajuda">
                      Destinatário sem inscrição estadual — preencha se a venda for interestadual, pra calcular o DIFAL.
                    </span>
                  </div>
                )}
              </div>
            );
          })
        )}
      </section>

      <section className="secao-emissao">
        <h2>Venda</h2>
        <div className="grade-campos">
          <div className="form-linha campo-largo">
            <label htmlFor="natureza">Natureza da operação</label>
            <input
              id="natureza" maxLength={60} value={naturezaOperacao}
              onChange={(e) => setNaturezaOperacao(e.target.value)}
            />
            <span className="ajuda">Como a venda aparece na nota. O padrão serve para a maioria das vendas.</span>
          </div>
          <div className="form-linha">
            <label htmlFor="presenca">Como foi a venda</label>
            <select id="presenca" value={presenca} onChange={(e) => setPresenca(Number(e.target.value))}>
              {(nfce ? PRESENCA_NFCE : PRESENCA).map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{rotulo}</option>)}
            </select>
          </div>
          <div className="form-linha">
            <label htmlFor="pagamento">Forma de pagamento</label>
            {formas.length > 0 ? (
              <select
                id="pagamento" value={formaId}
                onChange={(e) => {
                  setFormaId(e.target.value);
                  const escolhida = formas.find((f) => f.id === e.target.value);
                  if (escolhida) setPagamento(escolhida.codigo_tpag);
                }}
              >
                {formas.map((f) => <option key={f.id} value={f.id}>{f.nome}</option>)}
              </select>
            ) : (
              <select id="pagamento" value={pagamento} onChange={(e) => setPagamento(e.target.value)}>
                {PAGAMENTO.map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{rotulo}</option>)}
              </select>
            )}
          </div>
          {!nfce && (
            <div className="form-linha">
              <label htmlFor="frete">Frete</label>
              <select id="frete" value={frete} onChange={(e) => setFrete(Number(e.target.value))}>
                {FRETE.map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{rotulo}</option>)}
              </select>
            </div>
          )}
          <div className="form-linha campo-largo">
            <label htmlFor="informacoes">Informações complementares <span className="exemplo-campo">opcional</span></label>
            <textarea
              id="informacoes" maxLength={5000} rows={3} value={informacoes}
              onChange={(e) => setInformacoes(e.target.value)}
              placeholder="Ex.: número do pedido, condições de entrega"
            />
          </div>
        </div>
      </section>

      <div className="barra-salvar">
        <button type="button" disabled={enviando || produtos.length === 0} onClick={enviar}>
          {notaId
            ? (enviando ? "Reenviando…" : `Reenviar ${nomeNota}`)
            : (enviando ? "Emitindo…" : `Emitir ${nomeNota}`)}
        </button>
        {!notaId && <button
          type="button" className="secundario"
          disabled={salvandoRascunho || !pronto || rascunho.estado === "sumiu"}
          onClick={() => salvarRascunho()}
        >
          {salvandoRascunho ? "Salvando…" : "Salvar rascunho"}
        </button>}
        {rascunho.estado === "salvo" && rascunho.salvoEm && (
          <span className="ajuda">Rascunho salvo às {hora(rascunho.salvoEm)}</span>
        )}
        {rascunho.estado === "pendente" && (
          <span className="ajuda">Salvo neste computador — não sincronizado</span>
        )}
        {erroRascunho && <span className="erro" role="alert">{erroRascunho}</span>}
        <span className="ajuda">Total estimado <strong className="num" style={{ color: "var(--grafite)" }}>{formatarMoeda(total)}</strong></span>
        {erro && <span className="erro" role="alert">{erro}</span>}
      </div>
    </div>
  );
}
