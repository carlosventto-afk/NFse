import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Plus, Search } from "lucide-react";
import { atualizarProduto, criarProduto, listarProdutos } from "../api/produtos";
import type { Produto, ProdutoForm } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import PainelLateral from "../components/PainelLateral";
import { formatarMoeda, plural } from "../lib/formato";
import { COMBUSTIVEIS_ANP, COMBUSTIVEL_OUTRO } from "../lib/combustiveisAnp";
import { CSOSN_ICMS, CST_ICMS, CST_MONOFASICOS, type CodigoIcms } from "../lib/icms";
import { CST_PIS_COFINS, ORIGENS } from "../lib/nfe";

// Códigos com ST ou redução de base: a emissão ainda recusa (o XML desses
// grupos não é montado). Ficam visíveis, mas não dá para escolher.
const SEM_SUPORTE_NA_EMISSAO = new Set(["10", "15", "20", "30", "53", "70", "201", "202", "203"]);
// Quem destaca ICMS com alíquota na NF-e.
const PEDE_ALIQUOTA_ICMS = new Set(["00", "90", "900"]);
// PIS/COFINS com alíquota: tributável (01/02) e "outras" (49-99, opcional).
const PEDE_ALIQUOTA_PIS = new Set(["01", "02", "49", "99"]);

const VAZIO: ProdutoForm = {
  codigo_interno: "", descricao: "", ncm: "", cfop_padrao: "", unidade: "",
  cst_icms: "", csosn_icms: "", valor_unitario_padrao: "", eh_substituicao_tributaria: false,
  codigo_anp: null, descricao_anp: null, percentual_biodiesel: null, aliquota_ad_rem_icms: null,
  origem: 0, gtin: "", aliquota_icms: "", cst_pis: "", aliquota_pis: "", cst_cofins: "", aliquota_cofins: "",
  cest: "", unidade_tributavel: "", fator_unidade_tributavel: "",
};

function normalizar(dados: ProdutoForm): ProdutoForm {
  return {
    ...dados,
    cst_icms: dados.cst_icms?.trim() || null,
    csosn_icms: dados.csosn_icms?.trim() || null,
    valor_unitario_padrao: dados.valor_unitario_padrao?.toString().trim() || null,
    codigo_anp: dados.codigo_anp?.trim() || null,
    descricao_anp: dados.descricao_anp?.trim() || null,
    percentual_biodiesel: dados.percentual_biodiesel?.toString().trim() || null,
    aliquota_ad_rem_icms: dados.aliquota_ad_rem_icms?.toString().trim() || null,
    gtin: dados.gtin?.replace(/\D/g, "") || null,
    aliquota_icms: dados.aliquota_icms?.toString().trim().replace(",", ".") || null,
    cst_pis: dados.cst_pis?.trim() || null,
    aliquota_pis: dados.aliquota_pis?.toString().trim().replace(",", ".") || null,
    cst_cofins: dados.cst_cofins?.trim() || null,
    aliquota_cofins: dados.aliquota_cofins?.toString().trim().replace(",", ".") || null,
    cest: dados.cest?.replace(/\D/g, "") || null,
    unidade_tributavel: dados.unidade_tributavel?.trim().toUpperCase() || null,
    fator_unidade_tributavel: dados.fator_unidade_tributavel?.toString().trim().replace(",", ".") || null,
  };
}

// Qual opcao do seletor de combustivel representa o produto salvo: um item da lista
// (so se codigo E descricao baterem), "outro" (dados fora da lista) ou vazio.
function combustivelDoProduto(p: Pick<Produto, "codigo_anp" | "descricao_anp">): string {
  if (!p.codigo_anp && !p.descricao_anp) return "";
  const item = COMBUSTIVEIS_ANP.find((c) => c.codigo === p.codigo_anp && c.descricao === p.descricao_anp);
  return item ? item.codigo : COMBUSTIVEL_OUTRO;
}

interface SelectCodigoProps {
  id: string;
  rotulo: string;
  valor: string | null;
  opcoes: CodigoIcms[];
  onChange: (valor: string) => void;
}

function SelectCodigo({ id, rotulo, valor, opcoes, onChange }: SelectCodigoProps) {
  const atual = valor ?? "";
  // Produto antigo com codigo digitado a mao que nao esta na lista: mostra, em vez de esconder.
  const foraDaLista = atual !== "" && !opcoes.some((o) => o.codigo === atual);
  return (
    <div className="form-linha">
      <label htmlFor={id}>{rotulo}</label>
      <select id={id} value={atual} onChange={(e) => onChange(e.target.value)}>
        <option value="">— não informado —</option>
        {foraDaLista && <option value={atual}>{atual} — valor fora da lista</option>}
        {opcoes.map((o) => (
          <option key={o.codigo} value={o.codigo} disabled={SEM_SUPORTE_NA_EMISSAO.has(o.codigo)}>
            {o.codigo} — {o.descricao}{SEM_SUPORTE_NA_EMISSAO.has(o.codigo) ? " (ainda não emitido pelo sistema)" : ""}
          </option>
        ))}
      </select>
    </div>
  );
}

export default function ProdutosPage() {
  const [produtos, setProdutos] = useState<Produto[]>([]);
  const [editando, setEditando] = useState<Produto | null>(null);
  const [form, setForm] = useState<ProdutoForm>(VAZIO);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [combustivel, setCombustivel] = useState<string>("");
  const [aberto, setAberto] = useState(false);
  const [salvando, setSalvando] = useState(false);
  const [aba, setAba] = useState<"ativos" | "inativos" | "todos">("ativos");
  const [busca, setBusca] = useState("");

  async function carregar() {
    setCarregando(true);
    try {
      setProdutos(await listarProdutos());
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    carregar();
  }, []);

  function iniciarEdicao(produto: Produto) {
    setEditando(produto);
    const { id: _id, ativo: _ativo, ...resto } = produto;
    setForm(resto);
    setCombustivel(combustivelDoProduto(produto));
    setErro(null);
    setAberto(true);
  }

  function iniciarNovo() {
    setEditando(null);
    setForm(VAZIO);
    setCombustivel("");
    setErro(null);
    setAberto(true);
  }

  function fechar() {
    setAberto(false);
    setEditando(null);
  }

  const contagem = useMemo(() => ({
    ativos: produtos.filter((p) => p.ativo).length,
    inativos: produtos.filter((p) => !p.ativo).length,
    todos: produtos.length,
  }), [produtos]);

  const visiveis = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    return produtos
      .filter((p) => (aba === "todos" ? true : aba === "ativos" ? p.ativo : !p.ativo))
      .filter((p) => !termo || `${p.codigo_interno} ${p.descricao} ${p.ncm}`.toLowerCase().includes(termo));
  }, [produtos, aba, busca]);

  function atualizarCampo<K extends keyof ProdutoForm>(campo: K, valor: ProdutoForm[K]) {
    setForm((atual) => ({ ...atual, [campo]: valor }));
  }

  // A aliquota ad rem so existe para CST monofasico: ao trocar para outro CST, descarta o valor.
  function escolherCst(valor: string) {
    setForm((atual) => ({
      ...atual,
      cst_icms: valor,
      aliquota_ad_rem_icms: CST_MONOFASICOS.includes(valor) ? atual.aliquota_ad_rem_icms : null,
    }));
  }

  // Item da lista preenche codigo e descricao oficiais (e o pBio sugerido); "outro" libera
  // digitacao livre; vazio limpa tudo. Sempre recomeca os campos para nao herdar dado de outro combustivel.
  function escolherCombustivel(valor: string) {
    setCombustivel(valor);
    const item = COMBUSTIVEIS_ANP.find((c) => c.codigo === valor);
    setForm((atual) => ({
      ...atual,
      codigo_anp: item ? item.codigo : null,
      descricao_anp: item ? item.descricao : null,
      percentual_biodiesel: item?.pbioSugerido ?? null,
    }));
  }

  const combustivelDaLista = COMBUSTIVEIS_ANP.find((c) => c.codigo === combustivel);
  const combustivelManual = combustivel === COMBUSTIVEL_OUTRO;
  const cstMonofasico = CST_MONOFASICOS.includes(form.cst_icms ?? "");
  const pedePbio = combustivelDaLista ? combustivelDaLista.pedePbio : combustivelManual;

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    setSalvando(true);
    try {
      if (editando) {
        await atualizarProduto(editando.id, { ...normalizar(form), ativo: editando.ativo });
      } else {
        await criarProduto(normalizar(form));
      }
      fechar();
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar o produto");
    } finally {
      setSalvando(false);
    }
  }

  async function alternarAtivo(produto: Produto) {
    const { id, ...resto } = produto;
    await atualizarProduto(id, { ...resto, ativo: !produto.ativo });
    await carregar();
  }

  return (
    <div>
      <CabecalhoPagina
        titulo="Produtos"
        descricao="Cadastro usado pela NF-e: NCM, CFOP e a tributação de ICMS padrão de cada item. Produto inativo continua nas notas já emitidas, mas sai da lista de escolha na emissão."
        acoes={<button onClick={iniciarNovo}><Plus size={16} aria-hidden="true" />Novo produto</button>}
      />

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar produtos">
          {([["ativos", "Ativos"], ["inativos", "Inativos"], ["todos", "Todos"]] as const).map(([chave, rotulo]) => (
            <button key={chave} role="tab" className="aba" aria-selected={aba === chave} onClick={() => setAba(chave)}>
              {rotulo}<span className="aba-contagem">{contagem[chave]}</span>
            </button>
          ))}
        </div>
        <div className="barra-grade">
          <div className="busca-grade">
            <Search size={15} aria-hidden="true" />
            <input
              type="search" placeholder="Buscar por código, descrição ou NCM" aria-label="Buscar produto"
              value={busca} onChange={(e) => setBusca(e.target.value)}
            />
          </div>
        </div>

        {carregando && produtos.length === 0 ? (
          <div className="grade-vazia">Carregando produtos…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>{busca ? `Nenhum produto com “${busca}”.` : "Nenhum produto aqui."}</strong>
            <button className="link-acao" onClick={iniciarNovo}>Cadastrar um produto</button>
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Código</th><th>Descrição</th><th>NCM</th><th>CFOP</th><th>Un.</th>
                  <th className="col-valor">Valor padrão</th><th>Situação</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((produto) => (
                  <tr key={produto.id}>
                    <td className="num">{produto.codigo_interno}</td>
                    <td>
                      <button className="link-acao" onClick={() => iniciarEdicao(produto)}>{produto.descricao}</button>
                      {produto.codigo_anp && <span className="etiqueta-neutra">Combustível</span>}
                    </td>
                    <td className="num col-secundaria">{produto.ncm}</td>
                    <td className="num col-secundaria">{produto.cfop_padrao}</td>
                    <td className="col-secundaria">{produto.unidade}</td>
                    <td className="col-valor num">{produto.valor_unitario_padrao ? formatarMoeda(produto.valor_unitario_padrao) : "—"}</td>
                    <td><span className={`pilula ${produto.ativo ? "autorizada" : "cancelada"}`}>{produto.ativo ? "Ativo" : "Inativo"}</span></td>
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        <button className="secundario" onClick={() => iniciarEdicao(produto)}>Editar</button>
                        <button className={produto.ativo ? "acao-texto perigo" : "acao-texto"} onClick={() => alternarAtivo(produto)}>
                          {produto.ativo ? "Inativar" : "Reativar"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="rodape-grade">
          <span><strong>{plural(visiveis.length, "produto", "produtos")}</strong></span>
        </div>
      </div>

      {aberto && (
        <PainelLateral
          titulo={editando ? editando.descricao : "Novo produto"}
          subtitulo={editando ? `Código ${editando.codigo_interno}` : "Item que pode entrar numa NF-e"}
          aoFechar={fechar}
          aoEnviar={salvar}
          rodape={
            <>
              <button type="submit" disabled={salvando}>{salvando ? "Salvando…" : editando ? "Salvar alterações" : "Criar produto"}</button>
              <button type="button" className="secundario" onClick={fechar}>Cancelar</button>
              {erro && <span className="erro" role="alert">{erro}</span>}
            </>
          }
        >
          <section className="grupo-campos">
            <h3>Identificação</h3>
            <div className="linha-campos">
              <div className="form-linha">
                <label htmlFor="codigo_interno">Código interno</label>
                <input
                  id="codigo_interno" required value={form.codigo_interno}
                  onChange={(e) => atualizarCampo("codigo_interno", e.target.value)}
                />
              </div>
              <div className="form-linha">
                <label htmlFor="unidade">Unidade</label>
                <input
                  id="unidade" required placeholder="UN, KG, CX..." value={form.unidade}
                  onChange={(e) => atualizarCampo("unidade", e.target.value)}
                />
              </div>
            </div>
            <div className="form-linha">
              <label htmlFor="descricao">Descrição</label>
              <input
                id="descricao" required value={form.descricao}
                onChange={(e) => atualizarCampo("descricao", e.target.value)}
              />
            </div>
            <div className="linha-campos">
              <div className="form-linha">
                <label htmlFor="ncm">NCM</label>
                <input
                  id="ncm" required maxLength={8} value={form.ncm}
                  onChange={(e) => atualizarCampo("ncm", e.target.value)}
                />
              </div>
              <div className="form-linha">
                <label htmlFor="cfop_padrao">CFOP padrão</label>
                <input
                  id="cfop_padrao" required maxLength={4} value={form.cfop_padrao}
                  onChange={(e) => atualizarCampo("cfop_padrao", e.target.value)}
                />
              </div>
              <div className="form-linha">
                <label htmlFor="cest">CEST <span className="exemplo-campo">se houver</span></label>
                <input
                  id="cest" inputMode="numeric" maxLength={9} pattern="[0-9.]{7,9}" placeholder="06.011.00"
                  title="O CEST tem 7 dígitos" value={form.cest ?? ""}
                  onChange={(e) => atualizarCampo("cest", e.target.value)}
                />
              </div>
            </div>
            <div className="linha-campos">
              <div className="form-linha">
                <label htmlFor="unidade_tributavel">
                  Unidade de tributação <span className="exemplo-campo">se diferente da de venda</span>
                </label>
                <input
                  id="unidade_tributavel" maxLength={6} placeholder="KG"
                  required={!!form.fator_unidade_tributavel}
                  value={form.unidade_tributavel ?? ""}
                  onChange={(e) => atualizarCampo("unidade_tributavel", e.target.value.toUpperCase())}
                />
              </div>
              <div className="form-linha">
                <label htmlFor="fator_unidade_tributavel">
                  Quantidade por {form.unidade?.trim() || "unidade"} vendida
                </label>
                <input
                  id="fator_unidade_tributavel" inputMode="decimal" placeholder="13"
                  required={!!form.unidade_tributavel}
                  value={form.fator_unidade_tributavel ?? ""}
                  onChange={(e) => atualizarCampo("fator_unidade_tributavel", e.target.value)}
                />
              </div>
            </div>
            <span className="ajuda" style={{ display: "block", marginBottom: "0.75rem" }}>
              Ex.: botijão P13 vendido por unidade e tributado por quilo — unidade de tributação KG,
              quantidade 13. Em branco, a tributação usa a mesma unidade da venda.
            </span>
            <div className="form-linha">
              <label htmlFor="valor_unitario_padrao">Valor unitário padrão (opcional)</label>
              <input
                id="valor_unitario_padrao" inputMode="decimal" value={form.valor_unitario_padrao ?? ""}
                onChange={(e) => atualizarCampo("valor_unitario_padrao", e.target.value)}
              />
              <span className="ajuda">Sem valor aqui, a emissão exige informar o preço item a item.</span>
            </div>
            <div className="form-linha">
              <label htmlFor="gtin">Código de barras (GTIN/EAN) <span className="exemplo-campo">opcional</span></label>
              <input
                id="gtin" inputMode="numeric" maxLength={14} value={form.gtin ?? ""}
                onChange={(e) => atualizarCampo("gtin", e.target.value.replace(/\D/g, ""))}
              />
              <span className="ajuda">Sem código de barras, a nota sai com “SEM GTIN”.</span>
            </div>
          </section>
          <section className="grupo-campos">
            <h3>Tributação do ICMS</h3>
            <SelectCodigo
              id="cst_icms" rotulo="CST ICMS (regime normal)" valor={form.cst_icms}
              opcoes={CST_ICMS} onChange={escolherCst}
            />
            <SelectCodigo
              id="csosn_icms" rotulo="CSOSN ICMS (Simples Nacional)" valor={form.csosn_icms}
              opcoes={CSOSN_ICMS} onChange={(valor) => atualizarCampo("csosn_icms", valor)}
            />
            <span className="ajuda">
              Preencha apenas um dos dois, de acordo com o regime da empresa. Empresa do Simples Nacional
              que vende combustível usa o CST monofásico (02, 15, 53 ou 61) em vez do CSOSN — é uma
              exceção prevista na legislação.
            </span>
            <div className="form-linha">
              <label htmlFor="origem">Origem da mercadoria</label>
              <select
                id="origem" value={form.origem}
                onChange={(e) => atualizarCampo("origem", Number(e.target.value))}
              >
                {ORIGENS.map(([codigo, nome]) => <option key={codigo} value={codigo}>{nome}</option>)}
              </select>
            </div>
            {(PEDE_ALIQUOTA_ICMS.has(form.cst_icms ?? "") || PEDE_ALIQUOTA_ICMS.has(form.csosn_icms ?? "")) && (
              <div className="form-linha">
                <label htmlFor="aliquota_icms">Alíquota do ICMS na venda dentro do estado (%)</label>
                <input
                  id="aliquota_icms" inputMode="decimal" required={form.cst_icms === "00"}
                  value={form.aliquota_icms ?? ""}
                  onChange={(e) => atualizarCampo("aliquota_icms", e.target.value)}
                />
                <span className="ajuda">Na venda para outro estado vale a alíquota interestadual, calculada pelo sistema.</span>
              </div>
            )}
            <label className="linha-checkbox" style={{ marginTop: "0.75rem" }}>
              <input
                type="checkbox" checked={form.eh_substituicao_tributaria}
                onChange={(e) => atualizarCampo("eh_substituicao_tributaria", e.target.checked)}
              />
              Produto sujeito a substituição tributária
            </label>

          </section>
          <section className="grupo-campos">
            <h3>PIS e COFINS</h3>
            <span className="ajuda">
              No Simples Nacional pode deixar em branco: a nota sai com CST 49, sem valor, porque o imposto
              é pago no DAS. No Regime Normal é obrigatório — confirme os códigos com o contador.
            </span>
            {(["pis", "cofins"] as const).map((tributo) => {
              const campoCst = `cst_${tributo}` as const;
              const campoAliquota = `aliquota_${tributo}` as const;
              const nome = tributo.toUpperCase();
              return (
                <div className="linha-campos" key={tributo}>
                  <div className="form-linha">
                    <label htmlFor={campoCst}>CST do {nome}</label>
                    <select
                      id={campoCst} value={form[campoCst] ?? ""}
                      onChange={(e) => atualizarCampo(campoCst, e.target.value)}
                    >
                      <option value="">— padrão do Simples (49) —</option>
                      {CST_PIS_COFINS.map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{rotulo}</option>)}
                    </select>
                  </div>
                  {PEDE_ALIQUOTA_PIS.has(form[campoCst] ?? "") && (
                    <div className="form-linha" style={{ flex: "0 0 9rem" }}>
                      <label htmlFor={campoAliquota}>Alíquota (%)</label>
                      <input
                        id={campoAliquota} inputMode="decimal"
                        required={form[campoCst] === "01" || form[campoCst] === "02"}
                        placeholder={tributo === "pis" ? "ex.: 1,65" : "ex.: 7,60"}
                        value={form[campoAliquota] ?? ""}
                        onChange={(e) => atualizarCampo(campoAliquota, e.target.value)}
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </section>
          <section className="grupo-campos">
            <h3>Combustível</h3>
            <div className="form-linha">
              <label htmlFor="combustivel">Combustível (ANP)</label>
              <select id="combustivel" value={combustivel} onChange={(e) => escolherCombustivel(e.target.value)}>
                <option value="">— não é combustível —</option>
                {COMBUSTIVEIS_ANP.map((c) => (
                  <option key={c.codigo} value={c.codigo}>{c.descricao}</option>
                ))}
                <option value={COMBUSTIVEL_OUTRO}>Outro — informar manualmente</option>
              </select>
              <span className="ajuda">
                Só para produto que seja combustível: a NF-e exige o código e a descrição oficiais da ANP.
              </span>
            </div>

            {combustivel !== "" && (
              <>
                <div className="linha-campos">
                  <div className="form-linha" style={{ flex: "0 0 9.5rem" }}>
                    <label htmlFor="codigo_anp">Código na ANP</label>
                    <input
                      id="codigo_anp" inputMode="numeric" maxLength={9} pattern="[0-9]{9}"
                      title="O código da ANP tem 9 dígitos"
                      required={!!form.descricao_anp}
                      readOnly={!combustivelManual}
                      style={combustivelManual ? undefined : { background: "var(--superficie-alt)" }}
                      value={form.codigo_anp ?? ""}
                      onChange={(e) => atualizarCampo("codigo_anp", e.target.value.replace(/\D/g, ""))}
                    />
                  </div>
                  <div className="form-linha">
                    <label htmlFor="descricao_anp">Descrição na ANP</label>
                    <input
                      id="descricao_anp" maxLength={95} minLength={2}
                      required={!!form.codigo_anp}
                      readOnly={!combustivelManual}
                      style={combustivelManual ? undefined : { background: "var(--superficie-alt)" }}
                      value={form.descricao_anp ?? ""}
                      onChange={(e) => atualizarCampo("descricao_anp", e.target.value)}
                    />
                  </div>
                </div>
                <span className="ajuda" style={{ display: "block", marginBottom: "0.75rem" }}>
                  {combustivelManual
                    ? "Digite exatamente como consta na tabela de produtos da ANP (SIMP). O código tem 9 dígitos."
                    : "Preenchidos automaticamente com o texto oficial da ANP. Confira antes de salvar."}
                </span>
              </>
            )}

            {combustivelDaLista?.monofasico && !cstMonofasico && (
              <span className="ajuda" style={{ display: "block", marginBottom: "0.75rem" }}>
                Este combustível costuma ser tributado em regime monofásico: confira se o CST escolhido
                acima é um dos monofásicos (02, 15, 53 ou 61).
              </span>
            )}

            {pedePbio && (
              <div className="form-linha">
                <label htmlFor="percentual_biodiesel">Percentual de biodiesel (%)</label>
                <input
                  id="percentual_biodiesel" type="number" min="0" max="100" step="any"
                  value={form.percentual_biodiesel ?? ""}
                  onChange={(e) => atualizarCampo("percentual_biodiesel", e.target.value)}
                />
                <span className="ajuda">
                  {combustivelDaLista?.pbioSugerido
                    ? `Valor sugerido pela tabela: ${combustivelDaLista.pbioSugerido}%. Ajuste se o percentual vigente for outro.`
                    : "Informe o percentual de biodiesel vigente na mistura deste combustível."}
                </span>
              </div>
            )}

            {cstMonofasico && (
              <div className="form-linha">
                <label htmlFor="aliquota_ad_rem_icms">
                  Alíquota ad rem do ICMS (R$ por {form.unidade_tributavel?.trim() || form.unidade?.trim() || "unidade"})
                </label>
                <input
                  id="aliquota_ad_rem_icms" type="number" min="0.0001" step="any"
                  value={form.aliquota_ad_rem_icms ?? ""}
                  onChange={(e) => atualizarCampo("aliquota_ad_rem_icms", e.target.value)}
                />
                <span className="ajuda">
                  Valor em reais por litro (ou por kg, no GLP) definido no convênio do ICMS monofásico.
                </span>
              </div>
            )}
          </section>
        </PainelLateral>
      )}
    </div>
  );
}
